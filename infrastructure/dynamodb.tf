resource "aws_dynamodb_table" "ledger" {
  name         = "nusadata-dev-ledger"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "source_id"

  attribute {
    name = "source_id"
    type = "S"
  }
}