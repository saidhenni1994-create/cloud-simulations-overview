mock_provider "aws" {}

run "isolated_ec2_contract" {
  command = plan

  module {
    source = "./modules/private_compute"
  }

  variables {
    ami_id = "ami-0123456789abcdef0"
  }

  assert {
    condition     = output.network_contract.subnet_cidr == "10.40.1.0/24" && !output.network_contract.subnet_public_ip && !output.network_contract.instance_public_ip
    error_message = "The EC2 example must remain in the intended private subnet without a public IP."
  }

  assert {
    condition     = output.network_contract.metadata_tokens == "required" && output.network_contract.encrypted_root_disk
    error_message = "The EC2 example must require IMDSv2 and encrypt the root volume."
  }
}
