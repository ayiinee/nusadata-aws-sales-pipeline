resource "aws_sns_topic" "ops" {
  name = "nusadata-dev-ops"
}

resource "aws_sns_topic_subscription" "operator" {
  count     = var.ops_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.ops.arn
  protocol  = "email"
  endpoint  = var.ops_email
}

resource "aws_sns_topic_policy" "alarms" {
  arn = aws_sns_topic.ops.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "cloudwatch.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.ops.arn
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:aws:cloudwatch:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:alarm:nusadata-dev-*" }
      }
    }]
  })
}

locals {
  alarm_definitions = {
    dlq = {
      namespace  = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible", statistic = "Maximum", period = 60, threshold = 1, comparison = "GreaterThanOrEqualToThreshold"
      dimensions = { QueueName = aws_sqs_queue.ingest_dlq.name }
    }
    queue_age = {
      namespace  = "AWS/SQS", metric = "ApproximateAgeOfOldestMessage", statistic = "Maximum", period = 60, threshold = 300, comparison = "GreaterThanThreshold"
      dimensions = { QueueName = aws_sqs_queue.ingest.name }
    }
    lambda_errors = {
      namespace  = "AWS/Lambda", metric = "Errors", statistic = "Sum", period = 300, threshold = 1, comparison = "GreaterThanOrEqualToThreshold"
      dimensions = { FunctionName = aws_lambda_function.processor.function_name }
    }
    processing_failure = {
      namespace  = "NusaData/Dev", metric = "ProcessingFailure", statistic = "Sum", period = 60, threshold = 1, comparison = "GreaterThanOrEqualToThreshold"
      dimensions = { FunctionName = aws_lambda_function.processor.function_name }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "ops" {
  for_each            = local.alarm_definitions
  alarm_name          = "nusadata-dev-${replace(each.key, "_", "-")}"
  alarm_description   = "NusaData dev ${each.key}; see docs/runbook.md"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  statistic           = each.value.statistic
  period              = each.value.period
  threshold           = each.value.threshold
  comparison_operator = each.value.comparison
  dimensions          = each.value.dimensions
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
  ok_actions          = [aws_sns_topic.ops.arn]
}
