resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/nusadata-dev-processor"
  retention_in_days = 7
}