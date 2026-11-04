locals {
  bucket_purposes = toset([
    "raw",
    "curated",
    "quarantine",
    "results",
  ])

  bucket_suffix = "${data.aws_caller_identity.current.account_id}-${data.aws_region.current.region}"
}

resource "aws_s3_bucket" "data" {
  for_each = local.bucket_purposes

  bucket        = "nusadata-dev-${each.key}-${local.bucket_suffix}"
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "data" {
  for_each = aws_s3_bucket.data

  bucket = each.value.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "data" {
  for_each = aws_s3_bucket.data

  bucket = each.value.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  for_each = aws_s3_bucket.data

  bucket = each.value.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "require_tls" {
  for_each = aws_s3_bucket.data

  bucket = each.value.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = concat([
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"

        Action = "s3:*"

        Resource = [
          each.value.arn,
          "${each.value.arn}/*",
        ]

        Condition = {
          Bool = {
            "aws:SecureTransport" = "false"
          }
        }
      }
      ], each.key == "raw" ? [{
        Sid       = "RequireCreateOnlyUploads"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = "${each.value.arn}/incoming/*"
        Condition = {
          StringNotEquals = { "s3:if-none-match" = "*" }
        }
    }] : [])
  })
}

resource "aws_s3_bucket_versioning" "raw" {
  bucket = aws_s3_bucket.data["raw"].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "results" {
  bucket = aws_s3_bucket.data["results"].id

  rule {
    id     = "ExpireQueryResults"
    status = "Enabled"

    filter {}

    expiration {
      days = 7
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}
