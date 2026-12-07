mock_provider "aws" {}

run "table_contract" {
  command = plan

  assert {
    condition     = aws_dynamodb_table.observations.billing_mode == "PAY_PER_REQUEST" && aws_dynamodb_table.observations.hash_key == "id"
    error_message = "The sample should use an on-demand table with a string ID."
  }

  assert {
    condition     = aws_dynamodb_table.observations.point_in_time_recovery[0].enabled
    error_message = "The sample should demonstrate point-in-time recovery."
  }
}
