resource "aws_glue_catalog_database" "sales" {
  name = "nusadata_dev"
}

resource "aws_glue_catalog_table" "sales" {
  name          = "sales_curated"
  database_name = aws_glue_catalog_database.sales.name
  table_type    = "EXTERNAL_TABLE"
  parameters = {
    EXTERNAL       = "TRUE"
    classification = "json"
  }
  storage_descriptor {
    location      = "s3://${aws_s3_bucket.data["curated"].id}/sales/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"
    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
    }
    dynamic "columns" {
      for_each = [
        { name = "sale_id", type = "string" },
        { name = "product_id", type = "string" },
        { name = "quantity", type = "bigint" },
        { name = "unit_price_idr", type = "bigint" },
        { name = "revenue_idr", type = "bigint" },
        { name = "source_id", type = "string" },
        { name = "processed_at", type = "string" },
      ]
      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
  partition_keys {
    name = "sale_date"
    type = "string"
  }
  partition_keys {
    name = "branch_id"
    type = "string"
  }
}

resource "aws_athena_workgroup" "analytics" {
  name          = "nusadata-dev-analytics"
  force_destroy = true
  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = 10485760
    result_configuration {
      output_location = "s3://${aws_s3_bucket.data["results"].id}/athena/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
