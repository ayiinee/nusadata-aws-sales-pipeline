locals {
  operator_trust = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = concat([var.trusted_operator_arn], var.additional_operator_arns) }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role" "uploader" {
  for_each           = toset(["JKT", "BDG"])
  name               = "nusadata-dev-uploader-${lower(each.key)}"
  assume_role_policy = local.operator_trust
}

resource "aws_iam_role_policy" "uploader" {
  for_each = aws_iam_role.uploader
  name     = "nusadata-dev-upload-${lower(each.key)}"
  role     = each.value.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "s3:PutObject"
      Resource = "${aws_s3_bucket.data["raw"].arn}/incoming/${each.key}/*"
    }]
  })
}

resource "aws_iam_role" "analyst" {
  name               = "nusadata-dev-analyst"
  assume_role_policy = local.operator_trust
}

resource "aws_iam_role_policy" "analyst" {
  name = "nusadata-dev-analyst-access"
  role = aws_iam_role.analyst.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults", "athena:StopQueryExecution", "athena:GetWorkGroup"]
        Resource = aws_athena_workgroup.analytics.arn
      },
      {
        Effect = "Allow"
        Action = ["glue:GetDatabase", "glue:GetTable", "glue:GetPartitions", "glue:GetPartition", "glue:BatchGetPartition"]
        Resource = [
          "arn:aws:glue:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:catalog",
          aws_glue_catalog_database.sales.arn,
          aws_glue_catalog_table.sales.arn,
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetBucketLocation"]
        Resource = [aws_s3_bucket.data["curated"].arn, aws_s3_bucket.data["results"].arn]
      },
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.data["curated"].arn}/sales/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
        Resource = "${aws_s3_bucket.data["results"].arn}/athena/*"
      },
    ]
  })
}
