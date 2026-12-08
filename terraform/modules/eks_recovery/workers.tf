data "aws_region" "current" {}

resource "aws_ecr_repository" "workload" {
  name                 = var.name
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "workload" {
  repository = aws_ecr_repository.workload.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Retain the 30 most recent images of any tag status"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.cluster.id
}

resource "aws_route_table_association" "nodes" {
  count          = 2
  subnet_id      = aws_subnet.nodes[count.index].id
  route_table_id = aws_route_table.private.id
}

resource "aws_security_group" "endpoints" {
  name        = "${var.name}-endpoints"
  description = "TLS from private worker subnets"
  vpc_id      = aws_vpc.cluster.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoint_tls" {
  count             = 2
  security_group_id = aws_security_group.endpoints.id
  cidr_ipv4         = aws_subnet.nodes[count.index].cidr_block
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_endpoint" "interfaces" {
  for_each = toset(["ecr.api", "ecr.dkr", "ec2", "sts", "eks", "logs", "monitoring", "xray", "elasticloadbalancing", "eks-auth"])

  vpc_id              = aws_vpc.cluster.id
  service_name        = "com.amazonaws.${data.aws_region.current.name}.${each.value}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.nodes[*].id
  security_group_ids  = [aws_security_group.endpoints.id]
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.cluster.id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}

data "aws_iam_policy_document" "node_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "node" {
  name               = "${var.name}-worker"
  assume_role_policy = data.aws_iam_policy_document.node_trust.json
}

resource "aws_iam_role_policy_attachment" "node" {
  for_each = toset(["AmazonEKSWorkerNodePolicy", "AmazonEC2ContainerRegistryPullOnly", "AmazonEKS_CNI_Policy"])

  role       = aws_iam_role.node.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/${each.value}"
}

resource "aws_launch_template" "worker" {
  name_prefix = "${var.name}-"
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      encrypted   = true
      volume_type = "gp3"
      volume_size = 30
    }
  }
}

resource "aws_eks_node_group" "workers" {
  cluster_name    = aws_eks_cluster.reference.name
  node_group_name = "private-workers"
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = aws_subnet.nodes[*].id
  instance_types  = ["t3.medium"]
  ami_type        = "AL2023_x86_64_STANDARD"

  scaling_config {
    min_size     = 2
    desired_size = 2
    max_size     = 4
  }
  update_config {
    max_unavailable = 1
  }
  launch_template {
    id      = aws_launch_template.worker.id
    version = tostring(aws_launch_template.worker.latest_version)
  }
  depends_on = [
    aws_iam_role_policy_attachment.node,
    aws_vpc_endpoint.interfaces,
    aws_vpc_endpoint.s3,
    aws_route_table_association.nodes,
  ]
}

output "worker_contract" {
  value = {
    subnet_public_ip  = aws_subnet.nodes[*].map_public_ip_on_launch
    registry_mutable  = aws_ecr_repository.workload.image_tag_mutability
    image_scan        = aws_ecr_repository.workload.image_scanning_configuration[0].scan_on_push
    min_workers       = aws_eks_node_group.workers.scaling_config[0].min_size
    max_workers       = aws_eks_node_group.workers.scaling_config[0].max_size
    metadata_tokens   = aws_launch_template.worker.metadata_options[0].http_tokens
    encrypted_storage = aws_launch_template.worker.block_device_mappings[0].ebs[0].encrypted
    interface_names   = keys(aws_vpc_endpoint.interfaces)
  }
}

output "registry_url" {
  value = aws_ecr_repository.workload.repository_url
}
