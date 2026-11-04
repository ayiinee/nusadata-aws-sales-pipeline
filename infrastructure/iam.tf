resource "aws_iam_role" "processor" {
  name = "nusadata-dev-processor-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "lambda.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "processor" {
  name = "nusadata-dev-processor-access"
  role = aws_iam_role.processor.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "ReadRawSourceVersions"
        Effect = "Allow"

        Action = [
          "s3:GetObjectVersion",
        ]

        Resource = "${aws_s3_bucket.data["raw"].arn}/incoming/*"
      },
      {
        Sid    = "WriteProcessingResults"
        Effect = "Allow"

        Action = [
          "s3:PutObject",
        ]

        Resource = [
          "${aws_s3_bucket.data["curated"].arn}/sales/*",
          "${aws_s3_bucket.data["quarantine"].arn}/rejected/*",
        ]
      },
      {
        Sid    = "ManageProcessingLedger"
        Effect = "Allow"

        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
        ]

        Resource = aws_dynamodb_table.ledger.arn
      },
      {
        Sid    = "ConsumeIngestionQueue"
        Effect = "Allow"

        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes",
        ]

        Resource = aws_sqs_queue.ingest.arn
      },
      {
        Sid    = "WriteProcessorLogs"
        Effect = "Allow"

        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents",
        ]

        Resource = "${aws_cloudwatch_log_group.processor.arn}:*"
      }
    ]
  })
}