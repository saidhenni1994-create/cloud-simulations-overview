mock_provider "aws" {
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

run "private_eks_reference" {
  command = plan
  module {
    source = "./modules/eks_recovery"
  }
  variables {
    name               = "recovery-reference"
    availability_zones = ["us-east-1a", "us-east-1b"]
  }
  assert {
    condition     = output.security_contract.private_endpoint && !output.security_contract.public_endpoint && output.security_contract.audit_enabled
    error_message = "The EKS API must be private with audit logs enabled."
  }
  assert {
    condition     = tolist(output.security_contract.subnet_cidrs) == tolist(["10.60.0.0/24", "10.60.1.0/24"])
    error_message = "Use two distinct workload subnets."
  }
}
