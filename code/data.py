"""Read-only access to the kickoff dataset, with one as_of filter for every query.

Every record that reaches the agent goes through `visible()`. The cutoff is
inclusive (`<=`): a report dated on as_of counts (plan.md T3). Ad limits must
also be in effect by as_of (plan.md N1).
"""
import csv
import os
import re
import sqlite3
from typing import Dict, Iterable, List, Optional, Sequence

DATABASES = (
    "ab_tests", "ad_limits", "ads", "case_scopes", "delivery_report",
    "outcome_reports", "secondary_reports", "video_segment_metrics",
)
SCORED_REQUESTS = "marketing_requests.csv"
SAMPLE_REQUESTS = "sample_marketing_requests.csv"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DatasetNotFound(Exception):
    pass


def _check_date(value, field):
    # ISO dates compare correctly as strings only when every value is YYYY-MM-DD.
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError("%s is not a YYYY-MM-DD date: %r" % (field, value))


def visible(rows, as_of, date_fields=("reported_on",)):
    # type: (Iterable[Dict], str, Sequence[str]) -> List[Dict]
    """Keep rows whose every date in `date_fields` is <= as_of (inclusive).

    Example, case_50 (as_of 2026-01-27), ad limits with
    date_fields=("reported_on", "effective_on"):
      ad-limit_10 reported 2026-01-26 -> kept
      ad-limit_11 reported 2026-01-28 -> dropped (not known yet)
    """
    _check_date(as_of, "as_of")
    kept = []
    for row in rows:
        ok = True
        for field in date_fields:
            _check_date(row[field], field)
            if row[field] > as_of:
                ok = False
                break
        if ok:
            kept.append(row)
    return kept


def latest_report(rows, key_fields, date_field="reported_on"):
    # type: (Iterable[Dict], Sequence[str], str) -> Dict[tuple, Dict]
    """Latest row per key (plan.md N2). Pass rows that are already visible."""
    best = {}  # type: Dict[tuple, Dict]
    for row in rows:
        key = tuple(row[f] for f in key_fields)
        if key not in best or row[date_field] > best[key][date_field]:
            best[key] = row
    return best


def split_media_path(media_path):
    # type: (Optional[str]) -> List[str]
    """One ad can list several files, one per line (plan.md N13)."""
    if not media_path:
        return []
    return [p.strip() for p in media_path.split("\n") if p.strip()]


def _number(text):
    if text is None or text == "":
        return None
    value = float(text)
    return int(value) if value.is_integer() else value


class Dataset(object):
    def __init__(self, root):
        root = os.path.abspath(root)
        missing = [n for n in (SCORED_REQUESTS,) if not os.path.isfile(os.path.join(root, n))]
        missing += [n + ".sqlite" for n in DATABASES
                    if not os.path.isfile(os.path.join(root, n + ".sqlite"))]
        if not os.path.isdir(root) or missing:
            raise DatasetNotFound(
                "dataset not found: %s (missing: %s). Pass --dataset <path to the kickoff dataset/ folder>."
                % (root, ", ".join(missing) if os.path.isdir(root) else "the folder itself"))
        self.root = root
        self._conns = {}  # type: Dict[str, sqlite3.Connection]
        for name in DATABASES:
            path = os.path.join(root, name + ".sqlite")
            conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
            conn.row_factory = sqlite3.Row
            self._conns[name] = conn

    def close(self):
        for conn in self._conns.values():
            conn.close()

    def _query(self, db, sql, params=()):
        return [dict(r) for r in self._conns[db].execute(sql, params).fetchall()]

    # ---- requests -------------------------------------------------------
    def requests(self):
        # type: () -> List[Dict]
        """Scored rows first, in file order, then the samples (split = 'sample')."""
        out = []
        for name, split in ((SCORED_REQUESTS, "scored"), (SAMPLE_REQUESTS, "sample")):
            path = os.path.join(self.root, name)
            if not os.path.isfile(path):
                continue
            with open(path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    row["split"] = split
                    for field in ("budget_usd", "outcome_value_usd", "incentive_cost_usd",
                                  "secondary_limit_pct"):
                        row[field] = _number(row.get(field))
                    out.append(row)
        return out

    # ---- case-scoped records, all filtered by as_of ----------------------
    def scopes(self, case_id):
        # type: (str) -> List[Dict]
        """All scopes of the case, eligible or not. Scopes carry no date."""
        return self._query("case_scopes",
                           "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
                           (case_id,))

    def _scope_ids(self, case_id):
        return [s["scope_id"] for s in self.scopes(case_id)]

    def _in_scopes(self, db, table, scope_ids):
        if not scope_ids:
            return []
        marks = ",".join("?" * len(scope_ids))
        return self._query(db, "SELECT * FROM %s WHERE scope_id IN (%s)" % (table, marks),
                           tuple(scope_ids))

    def _by_deliveries(self, db, table, delivery_ids):
        if not delivery_ids:
            return []
        marks = ",".join("?" * len(delivery_ids))
        return self._query(db, "SELECT * FROM %s WHERE delivery_id IN (%s)" % (table, marks),
                           tuple(delivery_ids))

    def ad_limits(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        """Limits known AND in effect by as_of (plan.md T2, N1)."""
        rows = self._in_scopes("ad_limits", "ad_limits", self._scope_ids(case_id))
        return visible(rows, as_of, ("reported_on", "effective_on"))

    def limits_in_force(self, case_id, as_of):
        # type: (str, str) -> Dict[tuple, Dict]
        """One limit per (scope_id, ad_id): the latest effective_on wins (plan.md N1)."""
        return latest_report(self.ad_limits(case_id, as_of), ("scope_id", "ad_id"),
                             date_field="effective_on")

    def deliveries(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        rows = self._in_scopes("delivery_report", "delivery_report", self._scope_ids(case_id))
        return visible(rows, as_of, ("delivery_date",))

    def outcome_reports(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        ids = [d["delivery_id"] for d in self.deliveries(case_id, as_of)]
        return visible(self._by_deliveries("outcome_reports", "outcome_reports", ids), as_of)

    def secondary_reports(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        ids = [d["delivery_id"] for d in self.deliveries(case_id, as_of)]
        return visible(self._by_deliveries("secondary_reports", "secondary_reports", ids), as_of)

    def ab_tests(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        ids = [d["delivery_id"] for d in self.deliveries(case_id, as_of)]
        return visible(self._by_deliveries("ab_tests", "ab_tests", ids), as_of)

    def video_segments(self, case_id, as_of):
        # type: (str, str) -> List[Dict]
        ids = [d["delivery_id"] for d in self.deliveries(case_id, as_of)]
        return visible(self._by_deliveries("video_segment_metrics", "video_segment_metrics", ids),
                       as_of)

    # ---- lookups by delivery, for reference and peer deliveries (B3) -----
    def scopes_by_ids(self, scope_ids):
        # type: (Sequence[str]) -> Dict[str, Dict]
        """Scope rows by id, including peer scopes (case_id NULL)."""
        return {s["scope_id"]: s for s in self._in_scopes("case_scopes", "case_scopes", scope_ids)}

    def deliveries_by_ids(self, delivery_ids, as_of):
        # type: (Sequence[str], str) -> List[Dict]
        rows = self._by_deliveries("delivery_report", "delivery_report", list(delivery_ids))
        return visible(rows, as_of, ("delivery_date",))

    def peer_deliveries(self, campaign_id, as_of):
        # type: (str, str) -> List[Dict]
        """Deliveries of the campaign's peer ads (ads.ad_source = 'peer'), e.g. case_33 delivery_736."""
        peer_ads = [a["ad_id"] for a in self.ads(campaign_id) if a["ad_source"] == "peer"]
        if not peer_ads:
            return []
        marks = ",".join("?" * len(peer_ads))
        rows = self._query("delivery_report",
                           "SELECT * FROM delivery_report WHERE ad_id IN (%s)" % marks,
                           tuple(peer_ads))
        return visible(rows, as_of, ("delivery_date",))

    def reports_for(self, table, delivery_ids, as_of):
        # type: (str, Sequence[str], str) -> List[Dict]
        """Visible rows of outcome_reports, secondary_reports, ab_tests or
        video_segment_metrics for the given deliveries."""
        if table not in ("outcome_reports", "secondary_reports", "ab_tests",
                         "video_segment_metrics"):
            raise ValueError("unknown report table: %s" % table)
        return visible(self._by_deliveries(table, table, list(delivery_ids)), as_of)

    def ads(self, campaign_id):
        # type: (str) -> List[Dict]
        rows = self._query("ads", "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
                           (campaign_id,))
        for row in rows:
            row["media_files"] = split_media_path(row["media_path"])
        return rows

    def visible_counts(self, request):
        # type: (Dict) -> Dict[str, int]
        case_id, as_of = request["case_id"], request["as_of"]
        return {
            "scopes": len(self.scopes(case_id)),
            "ad_limits": len(self.ad_limits(case_id, as_of)),
            "deliveries": len(self.deliveries(case_id, as_of)),
            "outcome_reports": len(self.outcome_reports(case_id, as_of)),
            "secondary_reports": len(self.secondary_reports(case_id, as_of)),
            "ab_tests": len(self.ab_tests(case_id, as_of)),
            "video_segments": len(self.video_segments(case_id, as_of)),
        }
