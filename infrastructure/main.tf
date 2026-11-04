provider "aws" {
  region  = "ap-southeast-2"
  profile = var.aws_profile == "" ? null : var.aws_profile

  default_tags {
    tags = {
      Project     = "NusaData"
      Environment = "dev"
      Owner       = "Alvin"
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}
