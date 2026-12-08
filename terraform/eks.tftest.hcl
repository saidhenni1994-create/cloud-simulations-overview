mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { name = "us-east-1" }
  }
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

  assert {
    condition     = output.worker_contract.registry_mutable == "IMMUTABLE" && output.worker_contract.image_scan
    error_message = "The ECR registry must scan uploads and preserve tag immutability."
  }

  assert {
    condition     = !anytrue(output.worker_contract.subnet_public_ip) && output.worker_contract.metadata_tokens == "required" && output.worker_contract.encrypted_storage
    error_message = "Worker subnets and launch templates must enforce private addressing, IMDSv2, and encrypted storage."
  }

  assert {
    condition     = output.worker_contract.min_workers == 2 && output.worker_contract.max_workers == 4 && contains(output.worker_contract.interface_names, "ecr.dkr") && contains(output.worker_contract.interface_names, "elasticloadbalancing")
    error_message = "Retain bounded node scaling and private registry/load-balancer API connectivity."
  }
}
