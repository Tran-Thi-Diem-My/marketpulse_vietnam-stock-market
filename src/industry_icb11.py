"""Independent current-ICB analytics; no legacy conversion and no global regime edits."""
import hashlib
import io
import re

import numpy as np
import pandas as pd

from src.money_flow import ICB_LEVEL1_CURRENT


UNKNOWN = "UNVERIFIED"
KEYS = ["board", "symbol", "tradingDate"]
MAPPING_COLUMNS = ["symbol", "industry_code", "industry_name", "industry_name_vi", "source",
                   "classification_version", "verification_status", "verification_reason",
                   "classification_as_of", "source_url", "dataset_sha256"]


def normalized_universe(universe):
    result = universe.copy()
    result["symbol"] = result.symbol.astype("string").str.strip().str.upper()
    if result.empty or result.symbol.isna().any() or result.symbol.eq("").any() or result.symbol.duplicated().any():
        raise ValueError("Universe must contain unique nonempty stock symbols")
    return result


def validate_source_review(review, dataset_bytes):
    """Validate an auditable provider/reviewer attestation, not a license inference.

    The reviewed dataset must contain actual per-symbol classifications. The
    operator must establish authenticity/rights before signing this manifest.
    This function cannot authenticate a vendor contract or decide legal rights.
    """
    required = ["source_id", "source_url", "classification_version", "classification_as_of",
                "reviewed_by", "reviewed_at", "permission_evidence", "classification_evidence"]
    if any(not isinstance(review.get(k), str) or not review[k].strip() for k in required):
        raise ValueError("Incomplete source review/evidence")
    if (review.get("taxonomy") != "ICB11" or review.get("review_status") != "VERIFIED"
            or review.get("usage_permission") != "AUTHORIZED_LOCAL_ANALYSIS"):
        raise ValueError("Source taxonomy, verification and usage authorization must be established")
    if len(review.get("industry_codes", [])) != 11 or set(review.get("industry_codes", [])) != set(ICB_LEVEL1_CURRENT):
        raise ValueError("Source must explicitly identify the current eleven-industry taxonomy")
    if not review["source_url"].startswith("https://"):
        raise ValueError("Source evidence URL must use HTTPS")
    for key in ("classification_as_of", "reviewed_at"):
        date = pd.to_datetime(review[key], errors="coerce", utc=True)
        if pd.isna(date):
            raise ValueError(f"Invalid {key}")
    actual = hashlib.sha256(dataset_bytes).hexdigest()
    if review.get("dataset_sha256") != actual:
        raise ValueError("Classification dataset does not match its reviewed hash")
    return actual


def build_mapping(universe, candidates=None, review=None, dataset_bytes=None):
    """One row per universe symbol. Unverified proposals never become sector labels."""
    universe = normalized_universe(universe)
    mapping = pd.DataFrame({"symbol": universe.symbol})
    for column in MAPPING_COLUMNS[1:]:
        mapping[column] = ""
    mapping["verification_status"] = UNKNOWN
    mapping["verification_reason"] = "NO_VERIFIED_CURRENT_ICB_SOURCE"
    mapping["classification_version"] = "UNRESOLVED"
    mapping["source"] = "NONE"
    mapping["candidate_industry_code"] = ""
    mapping["candidate_industry_name"] = ""
    if review is not None:
        if candidates is None or dataset_bytes is None:
            raise ValueError("Source review requires the exact input dataset")
        validate_source_review(review, dataset_bytes)
    if candidates is None:
        return mapping.reset_index(drop=True)
    required = {"symbol", "industry_code", "industry_name", "source", "classification_version", "verification_status"}
    if not required.issubset(candidates):
        raise ValueError("Missing classification columns: " + str(sorted(required - set(candidates))))
    candidates = candidates.copy().fillna("")
    for column in required:
        candidates[column] = candidates[column].astype(str).str.strip()
    candidates["symbol"] = candidates.symbol.str.upper()
    if review is not None:
        evidence = pd.read_csv(io.BytesIO(dataset_bytes), dtype=str, keep_default_na=False)
        if not required.issubset(evidence):
            raise ValueError("Reviewed export lacks classification fields")
        for column in required:
            evidence[column] = evidence[column].astype(str).str.strip()
        evidence["symbol"] = evidence.symbol.str.upper()
        columns = sorted(required)
        if not candidates[columns].sort_values("symbol").reset_index(drop=True).equals(
                evidence[columns].sort_values("symbol").reset_index(drop=True)):
            raise ValueError("Candidate classifications differ from the reviewed export")
    if candidates.symbol.duplicated().any() or not candidates.symbol.isin(mapping.symbol).all():
        raise ValueError("Duplicate or out-of-universe classification symbols")
    if not candidates.verification_status.isin(["VERIFIED", UNKNOWN]).all():
        raise ValueError("Unsupported verification status")
    target = mapping.set_index("symbol")
    for row in candidates.itertuples(index=False):
        code = row.industry_code
        if code:
            if code not in ICB_LEVEL1_CURRENT:
                raise ValueError(f"Not a current ICB industry code: {code}")
            if row.industry_name not in ICB_LEVEL1_CURRENT[code]:
                raise ValueError(f"Industry name/code mismatch: {row.symbol}")
        if row.verification_status == "VERIFIED" and not code:
            raise ValueError("Verified classification requires an industry")
        target.loc[row.symbol, ["candidate_industry_code", "candidate_industry_name", "source", "classification_version"]] = [
            code, row.industry_name, row.source or "NONE", row.classification_version or "UNRESOLVED"]
        if review is not None:
            if row.source != review["source_id"] or row.classification_version != review["classification_version"]:
                raise ValueError("Row provenance differs from reviewed source/version")
        if review is not None and row.verification_status == "VERIFIED":
            target.loc[row.symbol, ["industry_code", "industry_name", "industry_name_vi", "verification_status",
                                    "verification_reason", "classification_as_of", "source_url", "dataset_sha256"]] = [
                code, ICB_LEVEL1_CURRENT[code][0], ICB_LEVEL1_CURRENT[code][1], "VERIFIED",
                "REVIEWED_PROVIDER_DATASET", review["classification_as_of"], review["source_url"], review["dataset_sha256"]]
        elif code:
            target.loc[row.symbol, "verification_reason"] = "CANDIDATE_ONLY_SOURCE_OR_ROW_UNVERIFIED"
    return target.reset_index()


def validate_mapping(mapping):
    if not set(MAPPING_COLUMNS).issubset(mapping):
        raise ValueError("Incomplete mapping schema")
    if mapping.symbol.isna().any() or mapping.symbol.duplicated().any():
        raise ValueError("Mapping must be unique per symbol")
    if not mapping.verification_status.isin(["VERIFIED", UNKNOWN]).all():
        raise ValueError("Unsupported mapping verification status")
    verified = mapping.verification_status.eq("VERIFIED")
    for row in mapping[verified].itertuples(index=False):
        if row.industry_code not in ICB_LEVEL1_CURRENT or row.industry_name != ICB_LEVEL1_CURRENT[row.industry_code][0]:
            raise ValueError("Invalid verified current ICB classification")
        if any(not str(getattr(row, field)).strip() or pd.isna(getattr(row, field))
               for field in ("source", "source_url", "classification_version", "classification_as_of", "dataset_sha256")):
            raise ValueError("Verified row lacks provenance")
        if not re.fullmatch(r"[0-9a-f]{64}", row.dataset_sha256):
            raise ValueError("Invalid dataset hash")
        if (not row.source_url.startswith("https://") or row.source in ("NONE", UNKNOWN)
                or row.classification_version == "UNRESOLVED"
                or pd.isna(pd.to_datetime(row.classification_as_of, errors="coerce", utc=True))):
            raise ValueError("Invalid verified-row source/version/date")
    if mapping.loc[~verified, "industry_code"].fillna("").ne("").any():
        raise ValueError("Unverified mapping must not publish an effective industry code")
    return verified


def group_industry_statistics(panel, summary, mapping):
    """Use the existing official return_pct; do not recalculate market returns.

    Classification is a snapshot applied retrospectively, NOT point-in-time
    membership. Every stock remains in exactly one sector or UNVERIFIED bucket.
    All eleven industries are emitted; empty groups retain missing measurements.
    """
    validate_mapping(mapping)
    required = set(KEYS + ["return_pct", "totalMatchValue"])
    if not required.issubset(panel) or not set(KEYS + ["totalMatch", "totalMatchValue"]).issubset(summary):
        raise ValueError("Missing panel/summary input fields")
    if panel.empty:
        raise ValueError("Cannot aggregate an empty market panel")
    if panel.duplicated(KEYS).any() or summary.duplicated(KEYS).any():
        raise ValueError("Duplicate stock/date/board keys")
    if not panel.board.isin(["HOSE", "HNX", "UPCOM"]).all():
        raise ValueError("Unsupported input board")
    if not panel.symbol.isin(mapping.symbol).all():
        raise ValueError("Mapping lacks observed stock symbols")
    data = panel[KEYS + ["return_pct", "totalMatchValue"]].merge(
        summary[KEYS + ["totalMatch", "totalMatchValue"]], on=KEYS, how="outer", validate="one_to_one",
        suffixes=("", "_summary"), indicator=True)
    if not data._merge.eq("both").all() or not np.array_equal(
            data.totalMatchValue.to_numpy(), data.totalMatchValue_summary.to_numpy(), equal_nan=True):
        raise ValueError("Panel and summary do not reconcile")
    data = data.drop(columns=["_merge", "totalMatchValue_summary"]).merge(mapping, on="symbol", validate="many_to_one")
    data["industry_code"] = data.industry_code.where(data.verification_status.eq("VERIFIED"), UNKNOWN)
    data["industry_code"] = data.industry_code.fillna(UNKNOWN)
    data["matched_value"] = pd.to_numeric(data.totalMatchValue, errors="coerce")
    data["matched_value"] = data.matched_value.where(np.isfinite(data.matched_value) & data.matched_value.ge(0))
    data["matched_volume"] = pd.to_numeric(data.totalMatch, errors="coerce")
    data["matched_volume"] = data.matched_volume.where(np.isfinite(data.matched_volume) & data.matched_volume.ge(0)
                                                      & data.matched_volume.eq(np.floor(data.matched_volume)))
    data["return_pct"] = pd.to_numeric(data.return_pct, errors="coerce")
    data["return_pct"] = data.return_pct.where(np.isfinite(data.return_pct))
    data["n_up"] = data.return_pct.gt(0).astype(int)
    data["n_down"] = data.return_pct.lt(0).astype(int)
    data["n_flat"] = data.return_pct.eq(0).astype(int)
    data["is_verified"] = data.verification_status.eq("VERIFIED").astype(int)
    data["verified_value"] = data.matched_value.where(data.is_verified.eq(1))
    expanded = pd.concat([data, data.assign(board="ALL")], ignore_index=True)
    keys = ["board", "tradingDate", "industry_code"]
    grouped = expanded.groupby(keys, dropna=False, sort=True)
    result = grouped.agg(n_stocks=("symbol", "size"), n_valid_returns=("return_pct", "count"),
        n_up=("n_up", "sum"), n_down=("n_down", "sum"), n_flat=("n_flat", "sum"),
        ew_return_pct=("return_pct", "mean"), median_return_pct=("return_pct", "median"),
        n_value_valid=("matched_value", "count"), n_volume_valid=("matched_volume", "count"))
    sums = grouped[["matched_value", "matched_volume"]].sum(min_count=1).rename(
        columns={"matched_value": "observed_matched_value", "matched_volume": "observed_matched_volume"})
    result = result.join(sums)
    scopes = expanded[["board", "tradingDate"]].drop_duplicates()
    grid = scopes.merge(pd.DataFrame({"industry_code": list(ICB_LEVEL1_CURRENT) + [UNKNOWN]}), how="cross")
    result = grid.merge(result.reset_index(), on=keys, how="left", validate="one_to_one")
    counts = ["n_stocks", "n_valid_returns", "n_up", "n_down", "n_flat", "n_value_valid", "n_volume_valid"]
    result[counts] = result[counts].fillna(0).astype(int)
    n = result.n_stocks.where(result.n_stocks.gt(0))
    result["n_unknown_returns"] = result.n_stocks - result.n_valid_returns
    result["net_advance"] = result.n_up - result.n_down
    result["net_breadth_pct"] = result.net_advance.div(result.n_valid_returns.where(result.n_valid_returns.gt(0))) * 100
    result["return_coverage_pct"] = result.n_valid_returns.div(n) * 100
    result["ad_ratio"] = result.n_up.div(result.n_down.where(result.n_down.gt(0)))
    result.loc[result.n_down.eq(0) & result.n_up.gt(0), "ad_ratio"] = np.inf
    for metric, count in (("value", "n_value_valid"), ("volume", "n_volume_valid")):
        result["matched_" + metric] = result["observed_matched_" + metric].where(result[count].eq(n))
        result[metric + "_coverage_pct"] = result[count].div(n) * 100
    scope_group = expanded.groupby(["board", "tradingDate"])
    coverage = scope_group.agg(scope_n_stocks=("symbol", "size"), scope_n_verified=("is_verified", "sum"),
                                scope_n_value_valid=("matched_value", "count"))
    scope_sums = scope_group[["matched_value", "verified_value"]].sum(min_count=1)
    coverage = coverage.join(scope_sums.rename(columns={"matched_value": "scope_observed_matched_value"}))
    # No verified members is known zero classified value, not missing source value.
    coverage.loc[coverage.scope_n_verified.eq(0), "verified_value"] = 0.
    coverage["scope_classification_coverage_pct"] = coverage.scope_n_verified.div(coverage.scope_n_stocks) * 100
    coverage["scope_verified_observed_value_share_pct"] = coverage.verified_value.div(
        coverage.scope_observed_matched_value.where(coverage.scope_observed_matched_value.gt(0))) * 100
    coverage["scope_matched_value"] = coverage.scope_observed_matched_value.where(
        coverage.scope_n_value_valid.eq(coverage.scope_n_stocks))
    result = result.merge(coverage.reset_index(), on=["board", "tradingDate"], validate="many_to_one")
    result["turnover_share_pct"] = result.matched_value.div(result.scope_matched_value.where(result.scope_matched_value.gt(0))) * 100
    result["industry_name"] = result.industry_code.map({k: v[0] for k, v in ICB_LEVEL1_CURRENT.items()}).fillna("Unverified classifications")
    result["industry_name_vi"] = result.industry_code.map({k: v[1] for k, v in ICB_LEVEL1_CURRENT.items()}).fillna("Chưa xác minh phân ngành")
    result["classification_mode"] = "SNAPSHOT_APPLIED_TO_HISTORY_NOT_POINT_IN_TIME"
    return result.sort_values(keys).reset_index(drop=True)


def reconcile_statistics(panel, summary, stats):
    """Conservation must include UNVERIFIED; compare directly with original inputs."""
    checks = []
    for source, column, output in ((panel, "totalMatchValue", "observed_matched_value"),
                                   (summary, "totalMatch", "observed_matched_volume")):
        original = source[KEYS + [column]].copy()
        numeric = pd.to_numeric(original[column], errors="coerce")
        valid = np.isfinite(numeric) & numeric.ge(0)
        if column == "totalMatch":
            valid &= numeric.eq(np.floor(numeric))
        original[column] = numeric.where(valid)
        original = pd.concat([original, original.assign(board="ALL")], ignore_index=True)
        expected = original.groupby(["board", "tradingDate"])[column].sum(min_count=1).sort_index()
        actual = stats.groupby(["board", "tradingDate"])[output].sum(min_count=1).sort_index()
        if not expected.index.equals(actual.index) or not np.allclose(expected, actual, rtol=1e-12, atol=.01, equal_nan=True):
            raise ValueError(f"Value conservation failed: {column}")
        checks.append(column)
    counts = stats.groupby(["board", "tradingDate"]).n_stocks.sum().sort_index()
    original = pd.concat([panel, panel.assign(board="ALL")]).groupby(["board", "tradingDate"]).size().sort_index()
    if not counts.equals(original.rename("n_stocks")):
        raise ValueError("Stock count conservation failed")
    if not (stats.n_up + stats.n_down + stats.n_flat).eq(stats.n_valid_returns).all():
        raise ValueError("Breadth count identity failed")
    original = panel[KEYS].copy()
    returns = pd.to_numeric(panel.return_pct, errors="coerce")
    returns = returns.where(np.isfinite(returns))
    original["n_up"] = returns.gt(0).astype(int)
    original["n_down"] = returns.lt(0).astype(int)
    original["n_flat"] = returns.eq(0).astype(int)
    original["n_valid_returns"] = returns.notna().astype(int)
    original = pd.concat([original, original.assign(board="ALL")], ignore_index=True)
    for column in ("n_up", "n_down", "n_flat", "n_valid_returns"):
        expected = original.groupby(["board", "tradingDate"])[column].sum().sort_index()
        actual = stats.groupby(["board", "tradingDate"])[column].sum().sort_index()
        if not expected.equals(actual):
            raise ValueError(f"Breadth conservation failed: {column}")
    return {"status": "PASS", "metrics": checks + ["stock_counts", "breadth_identity", "breadth_conservation"], "includes_unverified_bucket": True}


def make_heatmap(stats, board="ALL", metric="net_breadth_pct"):
    import plotly.graph_objects as go
    allowed = {"net_breadth_pct", "ew_return_pct", "matched_value", "matched_volume", "turnover_share_pct"}
    if metric not in allowed:
        raise ValueError("Unsupported heatmap metric")
    frame = stats[stats.board.eq(board) & stats.industry_code.isin(ICB_LEVEL1_CURRENT)].copy()
    if frame.empty:
        raise ValueError("No statistics for selected board")
    frame.loc[frame.n_stocks.eq(0), metric] = np.nan
    codes = list(ICB_LEVEL1_CURRENT)
    matrix = frame.pivot(index="industry_code", columns="tradingDate", values=metric).reindex(codes)
    signed = metric in ("net_breadth_pct", "ew_return_pct")
    heat = go.Heatmap(z=matrix.to_numpy(), x=matrix.columns.astype(str).tolist(),
        y=[ICB_LEVEL1_CURRENT[c][1] for c in codes], colorscale="RdYlGn" if signed else "Blues",
        zmid=0 if signed else None, zmin=-100 if metric == "net_breadth_pct" else None,
        zmax=100 if metric == "net_breadth_pct" else None, hoverongaps=False, colorbar={"title": metric})
    fig = go.Figure(heat)
    coverage = stats[stats.board.eq(board)].scope_classification_coverage_pct.min()
    fig.update_layout(title=f"ICB 11 · {board} · {metric} · minimum classification coverage {coverage:.2f}%",
                      xaxis_title="EOD trading date", height=650)
    if not np.isfinite(matrix.to_numpy(dtype=float)).any():
        fig.add_annotation(text="No verified sector observations. Blank cells are not zero returns or zero turnover.",
                           x=.5, y=1.08, xref="paper", yref="paper", showarrow=False)
    return fig
