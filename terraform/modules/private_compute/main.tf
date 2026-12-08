terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "ami_id" {
  description = "Regional AMI ID. The mock test supplies a synthetic ID."
  type        = string
}

resource "aws_vpc" "lab" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}

resource "aws_subnet" "private" {
  vpc_id                  = aws_vpc.lab.id
  cidr_block              = "10.40.1.0/24"
  map_public_ip_on_launch = false
}

resource "aws_security_group" "isolated" {
  name        = "support-lab-isolated"
  description = "Isolated lab instance with no inbound or outbound rules"
  vpc_id      = aws_vpc.lab.id
}

resource "aws_instance" "lab" {
  ami                         = var.ami_id
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private.id
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.isolated.id]

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    encrypted = true
  }
}

output "network_contract" {
  value = {
    subnet_cidr         = aws_subnet.private.cidr_block
    subnet_public_ip    = aws_subnet.private.map_public_ip_on_launch
    instance_public_ip  = aws_instance.lab.associate_public_ip_address
    metadata_tokens     = aws_instance.lab.metadata_options[0].http_tokens
    encrypted_root_disk = aws_instance.lab.root_block_device[0].encrypted
  }
}
