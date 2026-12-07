terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region                      = "us-east-1"
  skip_credentials_validation = true
  skip_requesting_account_id  = true
  skip_metadata_api_check     = true
}

resource "aws_dynamodb_table" "observations" {
  name         = "support-lab-observations"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  tags = {
    Environment = "simulation"
    Project     = "support-lab"
  }
}

data "aws_iam_policy_document" "read_observations" {
  statement {
    actions   = ["dynamodb:GetItem"]
    resources = [aws_dynamodb_table.observations.arn]
  }
}
