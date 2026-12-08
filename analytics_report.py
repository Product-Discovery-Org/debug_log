"""Read aggregate DebugLog traffic and click counts from GA4."""

from datetime import datetime, timedelta
from functools import partial
import json
import os
from urllib.error import URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


PROPERTY_ID = "568161443"
CREDENTIALS_ENV = "DEBUGLOG_GA4_SERVICE_ACCOUNT"
PERIODS = (1, 7, 30)
TOTALS = ("activeUsers", "sessions", "screenPageViews")
EVENTS = ("case_open", "source_click", "case_search", "case_write_click")
CARD_DIMENSION = "customEvent:case_id"
SOURCE_DIMENSION = "sessionSourceMedium"
REPORT_LIMIT = 100


class AnalyticsReportError(Exception):
    pass


def access_token(raw_credentials):
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.urllib3 import Request as GoogleRequest
    from google.oauth2.service_account import Credentials
    from urllib3 import PoolManager

    try:
        info = json.loads(raw_credentials)
        credentials = Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/analytics.readonly"],
        )
        with PoolManager() as http:
            credentials.refresh(partial(GoogleRequest(http), timeout=8))
        return credentials.token
    except (GoogleAuthError, KeyError, TypeError, ValueError) as error:
        raise AnalyticsReportError("GA4 서비스 계정 설정을 확인해 주세요.") from error


def query_reports(token, reports):
    request = Request(
        f"https://analyticsdata.googleapis.com/v1beta/properties/{PROPERTY_ID}:batchRunReports",
        data=json.dumps({"requests": reports}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=12) as response:
            return json.load(response)["reports"]
    except (URLError, TimeoutError, KeyError, ValueError) as error:
        raise AnalyticsReportError("GA4 결산을 불러오지 못했어요. 연결 설정을 확인하거나 잠시 뒤 다시 시도해 주세요.") from error


def report_request(start, end, metrics, dimension=None, events=()):
    report = {
        "dateRanges": [{"startDate": start, "endDate": end}],
        "metrics": [{"name": name} for name in metrics],
    }
    if dimension:
        report["dimensions"] = [{"name": dimension}]
        report["limit"] = str(REPORT_LIMIT)
        report["orderBys"] = [{"metric": {"metricName": metrics[0]}, "desc": True}]
    if events:
        report["dimensionFilter"] = {"filter": {
            "fieldName": "eventName",
            "inListFilter": {"values": list(events)},
        }}
    return report


def counts_by_dimension(report):
    return {
        row["dimensionValues"][0]["value"]: int(row["metricValues"][0]["value"])
        for row in report.get("rows", [])
    }


def limited(report):
    metadata = report.get("metadata", {})
    return bool(
        metadata.get("subjectToThresholding") or metadata.get("dataLossFromOtherRow")
        or metadata.get("samplingMetadatas") or report.get("rowCount", 0) > len(report.get("rows", []))
    )


def read_report(days):
    if days not in PERIODS:
        raise ValueError("조회 기간은 오늘, 최근 7일 또는 최근 30일 중에서 선택해 주세요.")
    raw_credentials = os.environ.get(CREDENTIALS_ENV)
    if not raw_credentials:
        raise AnalyticsReportError("GA4 조회 연결이 필요해요.")

    now = datetime.now(ZoneInfo("Asia/Seoul"))
    end = now.date().isoformat()
    start = (now.date() - timedelta(days=days - 1)).isoformat()
    token = access_token(raw_credentials)
    totals, events, sources, source_clicks = query_reports(token, [
        report_request(start, end, TOTALS),
        report_request(start, end, ("eventCount",), "eventName", EVENTS),
        report_request(start, end, ("sessions",), SOURCE_DIMENSION),
        report_request(start, end, ("eventCount",), SOURCE_DIMENSION, ("case_open",)),
    ])
    total_rows = totals.get("rows", [])
    total_values = [int(value["value"]) for value in total_rows[0]["metricValues"]] if total_rows else (
        [None] * len(TOTALS) if limited(totals) else [0] * len(TOTALS)
    )
    events_by_name = counts_by_dimension(events)
    sessions_by_source = counts_by_dimension(sources)
    clicks_by_source = counts_by_dimension(source_clicks)
    missing_events = None if limited(events) else 0
    missing_sessions = None if limited(sources) else 0
    missing_clicks = None if limited(source_clicks) else 0
    source_names = sessions_by_source.keys() | clicks_by_source.keys()
    source_rows = [
        {
            "source": name,
            "sessions": sessions_by_source.get(name, missing_sessions),
            "cardClicks": clicks_by_source.get(name, missing_clicks),
        }
        for name in source_names
    ]
    source_rows.sort(key=lambda row: (-(row["sessions"] or 0), -(row["cardClicks"] or 0), row["source"]))

    cards = None
    cards_limited = False
    if events_by_name.get("case_open", 0):
        try:
            card_report, = query_reports(token, [
                report_request(start, end, ("eventCount",), CARD_DIMENSION, ("case_open",)),
            ])
            cards_limited = limited(card_report)
            cards = [
                {"id": case_id, "clicks": count}
                for case_id, count in counts_by_dimension(card_report).items()
                if case_id not in ("(not set)", "(other)", "")
            ]
        except AnalyticsReportError:
            # GA4 returns an error until the event-scoped custom dimension is available.
            pass
    elif missing_events == 0:
        cards = []

    return {
        "start": start, "end": end,
        "totals": dict(zip(TOTALS, total_values)),
        "events": {name: events_by_name.get(name, missing_events) for name in EVENTS},
        "sources": source_rows, "cards": cards,
        "limited": cards_limited or any(map(limited, (totals, events, sources, source_clicks))),
    }
