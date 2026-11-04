resource "aws_lambda_function" "processor" {
  function_name    = "nusadata-dev-processor"
  role             = aws_iam_role.processor.arn
  handler          = "src.handler.lambda_handler"
  runtime          = "python3.13"
  architectures    = ["x86_64"]
  timeout          = 30
  memory_size      = 256
  filename         = "${path.module}/../build/processor.zip"
  source_code_hash = filebase64sha256("${path.module}/../build/processor.zip")

  environment {
    variables = {
      RAW_BUCKET        = aws_s3_bucket.data["raw"].id
      CURATED_BUCKET    = aws_s3_bucket.data["curated"].id
      QUARANTINE_BUCKET = aws_s3_bucket.data["quarantine"].id
      LEDGER_TABLE      = aws_dynamodb_table.ledger.name
    }
  }
  depends_on = [aws_iam_role_policy.processor, aws_cloudwatch_log_group.processor]
}

resource "aws_lambda_event_source_mapping" "ingest" {
  event_source_arn                   = aws_sqs_queue.ingest.arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = 1
  maximum_batching_window_in_seconds = 0
  function_response_types            = ["ReportBatchItemFailures"]
  scaling_config {
    maximum_concurrency = 2
  }
}
