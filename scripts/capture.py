"""Export bounded logs, alarm action history and deployed configuration evidence."""
import json
from datetime import datetime, timedelta, timezone

from scripts.manage import ROOT, outputs, save, session


def main():
    cfg = outputs()
    base = session(region=cfg["region"])
    target = ROOT / "evidence" / "operations"
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=3)
    cw = base.client("cloudwatch")
    alarms = cw.describe_alarms(AlarmNamePrefix="nusadata-dev-")["MetricAlarms"]
    histories = {}
    for alarm in alarms:
        histories[alarm["AlarmName"]] = cw.describe_alarm_history(
            AlarmName=alarm["AlarmName"], StartDate=start, EndDate=end, MaxRecords=100,
        )["AlarmHistoryItems"]
    save(target / "alarm-history.json", histories)
    save(target / "alarm-states.json", [{"name": alarm["AlarmName"], "state": alarm["StateValue"]} for alarm in alarms])
    metrics = cw.get_metric_statistics(
        Namespace="NusaData/Dev", MetricName="ProcessingFailure",
        Dimensions=[{"Name": "FunctionName", "Value": cfg["function_name"]}],
        StartTime=start, EndTime=end, Period=60, Statistics=["Sum"],
    )
    save(target / "processing-failures.json", metrics)
    events = []
    logs = base.client("logs")
    for page in logs.get_paginator("filter_log_events").paginate(
        logGroupName="/aws/lambda/" + cfg["function_name"],
        startTime=int(start.timestamp() * 1000), endTime=int(end.timestamp() * 1000),
        PaginationConfig={"MaxItems": 1000},
    ):
        events.extend(page.get("events", []))
    save(target / "lambda-logs.json", events)
    function = base.client("lambda").get_function_configuration(FunctionName=cfg["function_name"])
    mapping = base.client("lambda").get_event_source_mapping(UUID=cfg["event_source_mapping_uuid"])
    save(target / "deployed-configuration.json", {
        "runtime": function["Runtime"], "memory_mib": function["MemorySize"], "timeout_seconds": function["Timeout"],
        "environment": function["Environment"]["Variables"], "mapping_state": mapping["State"],
        "batch_size": mapping["BatchSize"], "response_types": mapping["FunctionResponseTypes"],
    })
    print("Exported", len(events), "log events and alarm action history to", target)


if __name__ == "__main__":
    main()
