output "account_id" {
  description = "AWS account used for this deployment"
  value       = data.aws_caller_identity.current.account_id
}

output "caller_arn" {
  description = "Identity used by Terraform"
  value       = data.aws_caller_identity.current.arn
}

output "region" {
  description = "AWS deployment region"
  value       = data.aws_region.current.region
}

output "bucket_names" {
  description = "Project buckets grouped by purpose."

  value = {
    for purpose, bucket in aws_s3_bucket.data :
    purpose => bucket.id
  }
}

output "ingest_queue_url" {
  value = aws_sqs_queue.ingest.url
}

output "ingest_queue_arn" {
  value = aws_sqs_queue.ingest.arn
}

output "dlq_url" {
  value = aws_sqs_queue.ingest_dlq.url
}

output "ledger_table_name" {
  value = aws_dynamodb_table.ledger.name
}

output "function_name" {
  value = aws_lambda_function.processor.function_name
}
output "event_source_mapping_uuid" {
  value = aws_lambda_event_source_mapping.ingest.uuid
}
output "database_name" {
  value = aws_glue_catalog_database.sales.name
}
output "table_name" {
  value = aws_glue_catalog_table.sales.name
}
output "workgroup_name" {
  value = aws_athena_workgroup.analytics.name
}
output "uploader_role_arns" {
  value = { for branch, role in aws_iam_role.uploader : branch => role.arn }
}
output "analyst_role_arn" {
  value = aws_iam_role.analyst.arn
}
output "ops_topic_arn" {
  value = aws_sns_topic.ops.arn
}
