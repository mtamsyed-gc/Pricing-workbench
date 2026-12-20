"""Exposure builder, gate V0 (pinned IP4-8, IP4-9, IP4-11 and IP4-15, and a synthetic contract version with one renamed column),
coverage."""
import csv
import json

from _util import FIX, REPO, catalogue, raises, tmpdir

from pw import GateFailed, MappingRequired
from pw.exposure import build_exposure, check_contract, coverage_report, load_field_map, read_manifest

D = FIX / "EXPO_SYN"
RENAMED_FROM, RENAMED_TO = "Region Group", "RegionGroupName"
SYN_VERSION = "SYN-IP4-9"


def _syn_contract_run(d, with_map: bool):
    """Synthetic Merit contract version: IP4-8 with one renamed dim_life column; the run's dim_life uses it."""
    pinned = json.loads((REPO / "contracts" / "merit_model_contract_IP4-8.json").read_text(encoding="utf-8"))
    syn = json.loads(json.dumps(pinned))
    syn["version"] = SYN_VERSION
    syn["tables"]["dim_life"]["columns"] = [[RENAMED_TO if c == RENAMED_FROM else c, t]
                                            for c, t in syn["tables"]["dim_life"]["columns"]]
    cdir = d / "contracts"
    cdir.mkdir()
    (cdir / "merit_model_contract_IP4-8.json").write_text(json.dumps(pinned), encoding="utf-8")
    (cdir / f"merit_model_contract_{SYN_VERSION}.json").write_text(json.dumps(syn), encoding="utf-8")
    fm = load_field_map()
    if with_map:
        v = json.loads(json.dumps(fm["versions"]["IP4-8"]))
        v["required"]["region_group"] = RENAMED_TO
        fm["versions"][SYN_VERSION] = v
    with (D / "dim_life.csv").open(newline="", encoding="utf-8") as f, (d / "dim_life.csv").open("w", newline="", encoding="utf-8") as g:
        r = csv.reader(f)
        w = csv.writer(g, lineterminator="\n")
        hdr = next(r)
        w.writerow([RENAMED_TO if h == RENAMED_FROM else h for h in hdr])
        w.writerows(r)
    return cdir, fm


def test_v0_same_version_ok():
    r = check_contract(D / "dim_life.csv", read_manifest(D / "run_manifest.csv"))
    assert r["status"] == "OK" and r["version"] == "IP4-8" and not r["missing"]


def test_v0_ip4_9_pinned_ok_and_same_layout():
    """CR #25: Merit v7.5.0 (IP4-9) is pinned beside IP4-8; same dim_life layout, so both pass V0 and build equal cells."""
    pins = {v: json.loads((REPO / "contracts" / f"merit_model_contract_{v}.json").read_text(encoding="utf-8"))
            for v in ("IP4-8", "IP4-9")}
    assert pins["IP4-9"]["version"] == "IP4-9"
    assert pins["IP4-9"]["tables"]["dim_life"]["columns"] == pins["IP4-8"]["tables"]["dim_life"]["columns"]
    assert load_field_map()["versions"]["IP4-9"] == load_field_map()["versions"]["IP4-8"]
    r = check_contract(D / "dim_life.csv", {"contract_version": "IP4-9"})
    assert r["status"] == "OK" and r["map_version"] == "IP4-9" and not r["missing"] and r["column_diff"] == {
        "added": [], "removed": []}
    ex9 = build_exposure(D / "dim_life.csv", D / "maps", contract_version="IP4-9", strict=False)
    ex8 = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False)
    assert ex9.v0["status"] == "OK" and ex8.v0["status"] == "OK" and ex8.v0["version"] == "IP4-8"
    assert ex9.cells.equals(ex8.cells)


def _ip4_11_dim_life(d):
    """The EXPO_SYN dim_life in the IP4-11 layout: Merit v7.6.0+ adds ScopeStatus and ScopeRule (in scope, no rule)."""
    out = d / "dim_life.csv"
    with (D / "dim_life.csv").open(newline="", encoding="utf-8") as f, out.open("w", newline="", encoding="utf-8") as g:
        r = csv.reader(f)
        w = csv.writer(g, lineterminator="\n")
        w.writerow(next(r) + ["ScopeStatus", "ScopeRule"])
        for row in r:
            w.writerow(row + ["In scope", ""])
    return out


def test_v0_ip4_11_pinned_ok_and_same_cells():
    """CR #27: Merit v7.8.2 (IP4-11) is pinned beside IP4-8 and IP4-9; dim_life adds two scope columns the builder
    does not use, so V0 is OK on the IP4-11 layout and the cells equal those of the IP4-8 run."""
    pins = {v: json.loads((REPO / "contracts" / f"merit_model_contract_{v}.json").read_text(encoding="utf-8"))
            for v in ("IP4-9", "IP4-11")}
    assert pins["IP4-11"]["version"] == "IP4-11"
    c9 = [c for c, _ in pins["IP4-9"]["tables"]["dim_life"]["columns"]]
    c11 = [c for c, _ in pins["IP4-11"]["tables"]["dim_life"]["columns"]]
    assert [c for c in c11 if c not in c9] == ["ScopeStatus", "ScopeRule"] and not [c for c in c9 if c not in c11]
    assert load_field_map()["versions"]["IP4-11"] == load_field_map()["versions"]["IP4-9"]
    with tmpdir() as d:
        dl = _ip4_11_dim_life(d)
        r = check_contract(dl, {"contract_version": "IP4-11"})
        assert r["status"] == "OK" and r["map_version"] == "IP4-11" and not r["missing"] and r["column_diff"] == {
            "added": [], "removed": []}
        ex11 = build_exposure(dl, D / "maps", contract_version="IP4-11", strict=False)
        ex8 = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False)
        assert ex11.v0["status"] == "OK" and ex11.cells.equals(ex8.cells)
    # an IP4-8-layout file declared as IP4-11 is a WARN naming the two missing scope columns, never a silent OK
    r = check_contract(D / "dim_life.csv", {"contract_version": "IP4-11"})
    assert r["status"] == "WARN" and r["column_diff"]["removed"] == ["ScopeStatus", "ScopeRule"]


IP4_15_NEW = ["Opt_1", "Opt_2", "Opt_3", "Opt_4", "Opt_5", "ReinsuredPct", "ReinsuredPctSource", "TreatyCededPct",
              "CededPct"]          # dim_life columns Merit added from IP4-12 (optional fields) and IP4-13 (reinsured shares)


def _ip4_15_dim_life(d):
    """The EXPO_SYN dim_life in the IP4-15 layout: the IP4-11 layout plus Opt_1-5 and the reinsured shares, filled as
    Merit writes them with no optional field mapped and no RI tabs (blank; 100% reinsured for the payer)."""
    out = d / "dim_life_ip4_15.csv"
    with (D / "dim_life.csv").open(newline="", encoding="utf-8") as f, out.open("w", newline="", encoding="utf-8") as g:
        r = csv.reader(f)
        w = csv.writer(g, lineterminator="\n")
        w.writerow(next(r) + IP4_15_NEW + ["ScopeStatus", "ScopeRule"])
        for row in r:
            w.writerow(row + ["", "", "", "", "", "1", "Payer not in the policy table: 100%", "", "", "In scope", ""])
    return out


def test_v0_ip4_15_pinned_ok_and_same_cells():
    """CR #28: Merit v12.8.0 (IP4-15) is pinned beside IP4-8, IP4-9 and IP4-11. Since IP4-11 dim_life gained the five
    optional fields (IP4-12) and the four reinsured-share columns (IP4-13), none of which the builder uses; IP4-14 and
    IP4-15 changed fact_claims only. V0 is OK on the IP4-15 layout and the cells equal those of the IP4-8 run."""
    pins = {v: json.loads((REPO / "contracts" / f"merit_model_contract_{v}.json").read_text(encoding="utf-8"))
            for v in ("IP4-11", "IP4-15")}
    assert pins["IP4-15"]["version"] == "IP4-15"
    c11 = [c for c, _ in pins["IP4-11"]["tables"]["dim_life"]["columns"]]
    c15 = [c for c, _ in pins["IP4-15"]["tables"]["dim_life"]["columns"]]
    assert [c for c in c15 if c not in c11] == IP4_15_NEW and not [c for c in c11 if c not in c15]
    assert load_field_map()["versions"]["IP4-15"] == load_field_map()["versions"]["IP4-11"]
    with tmpdir() as d:
        dl = _ip4_15_dim_life(d)
        r = check_contract(dl, {"contract_version": "IP4-15"})
        assert r["status"] == "OK" and r["map_version"] == "IP4-15" and not r["missing"] and r["column_diff"] == {
            "added": [], "removed": []}
        ex15 = build_exposure(dl, D / "maps", contract_version="IP4-15", strict=False)
        ex8 = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False)
        assert ex15.v0["status"] == "OK" and ex15.cells.equals(ex8.cells)
        # IP4-13 and IP4-14 (Merit v8.0.9 to v11.5.0) are not pinned; their dim_life is the IP4-15 one, so V0 warns
        # only that the version is not pinned: no missing field, no column diff
        for v in ("IP4-13", "IP4-14"):
            r = check_contract(dl, {"contract_version": v})
            assert r["status"] == "WARN" and r["map_version"] == "IP4-15" and not r["missing"]
            assert r["column_diff"] == {"added": [], "removed": []} and any("not pinned" in m for m in r["messages"])
        # an IP4-11-layout file declared as IP4-15 is a WARN naming the nine missing columns, never a silent OK
        r = check_contract(_ip4_11_dim_life(d), {"contract_version": "IP4-15"})
        assert r["status"] == "WARN" and r["column_diff"]["removed"] == IP4_15_NEW


def test_v0_unknown_version_checked_against_latest_pin():
    """IP4-10 (Merit v7.6.x) is not pinned: V0 warns and checks against the latest version by number (IP4-15 since
    CR #28), not by string order (which would pick IP4-9). An IP4-11-layout file then shows the nine columns Merit
    added later as the column diff; no required field is missing."""
    with tmpdir() as d:
        r = check_contract(_ip4_11_dim_life(d), {"contract_version": "IP4-10"})
        assert r["status"] == "WARN" and r["map_version"] == "IP4-15" and not r["missing"]
        assert r["column_diff"] == {"added": [], "removed": IP4_15_NEW}
        r = check_contract(_ip4_15_dim_life(d), {"contract_version": "IP4-12"})
        assert r["status"] == "WARN" and r["map_version"] == "IP4-15" and not r["missing"]
        assert r["column_diff"] == {"added": [], "removed": []}


def test_v0_synthetic_renamed_column_with_field_map_entry_proceeds():
    with tmpdir() as d:
        cdir, fm = _syn_contract_run(d, with_map=True)
        # pinned + field-map entry: same version, proceed
        r = check_contract(d / "dim_life.csv", {"contract_version": SYN_VERSION}, field_map=fm, contracts_dir=cdir)
        assert r["status"] == "OK" and r["map_version"] == SYN_VERSION
        # field-map entry but contract not pinned (new version): proceed with a warning and the column diff against the
        # latest pin by number (IP4-15 since CR #28, which also lists the scope columns, the optional fields and the
        # reinsured shares this IP4-8-layout file lacks)
        r = check_contract(d / "dim_life.csv", {"contract_version": SYN_VERSION}, field_map=fm)
        assert r["status"] == "WARN" and r["column_diff"]["added"] == [RENAMED_TO]
        assert sorted(r["column_diff"]["removed"]) == sorted([RENAMED_FROM, "ScopeStatus", "ScopeRule"] + IP4_15_NEW)
        ex = build_exposure(d / "dim_life.csv", D / "maps", contract_version=SYN_VERSION, field_map=fm, strict=False)
        ex0 = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False)
        assert ex.cells.drop(columns="cell_id").equals(ex0.cells.drop(columns="cell_id"))


def test_v0_renamed_column_without_map_entry_stops():
    with tmpdir() as d:
        cdir, fm = _syn_contract_run(d, with_map=False)
        r = check_contract(d / "dim_life.csv", {"contract_version": SYN_VERSION}, field_map=fm, contracts_dir=cdir)
        assert r["status"] == "STOP" and r["missing"] == [{"field": "region_group", "column": RENAMED_FROM}]
        e = raises(GateFailed, build_exposure, d / "dim_life.csv", D / "maps", contract_version=SYN_VERSION, field_map=fm)
        assert e.gate == "V0"


def test_v0_unknown_version_all_fields_present_warns():
    r = check_contract(D / "dim_life.csv", {"contract_version": "IP4-99"})
    assert r["status"] == "WARN" and any("not pinned" in m for m in r["messages"])


def test_exposure_cells_and_mapping_required():
    e = raises(MappingRequired, build_exposure, D / "dim_life.csv", D / "maps", D / "run_manifest.csv")
    assert all(i["map"] == "plan_map.csv" and i["source_plan"] == "Plan 9 Legacy" for i in e.items)
    ex = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False, snapshot_date="2025-07-01")
    c = ex.cells
    assert {"product_type", "tpa", "plan", "age", "member_category", "maternity_eligible", "written_ly", "written_prem",
            "lives_inforce", "uwy"} <= set(c.columns)
    assert set(c["member_category"]) == {"EMPLOYEE", "SPOUSE", "CHILD", "PARENT"}
    assert c["lives_inforce"].sum() > 0
    assert abs(c["written_prem"].sum() + ex.unmatched_rows["written_prem"].sum()
               - sum(float(r["WrittenPrem_Net"]) for r in csv.DictReader((D / "dim_life.csv").open(encoding="utf-8")))) < 1e-4


def test_coverage_report_and_gate():
    ex = build_exposure(D / "dim_life.csv", D / "maps", D / "run_manifest.csv", strict=False)
    rep = coverage_report(catalogue("CAT_ALPHA"), ex)
    assert rep["status"] == "PASS" and rep["matched_share"] >= 0.95
    st = rep["by_status"].set_index("status")
    assert {"PRICED", "REFER", "UNMATCHED"} == set(st.index)
    assert abs(st["written_prem_share"].sum() - 1.0) < 1e-9
    assert rep["defaulted_share"]["copay_op_diag"] > 0.9       # Merit has no co-pay field: catalogue default used
    assert rep["network_mismatch_share"] == 0.0
    raises(GateFailed, coverage_report, catalogue("CAT_ALPHA"), ex, threshold=0.999)
