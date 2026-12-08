resource "aws_cloudwatch_log_group" "control_plane" {
  name              = "/aws/eks/${var.name}/cluster"
  retention_in_days = 30
}

resource "aws_cloudwatch_log_group" "application" {
  name              = "/reference/recovery-lab/metrics"
  retention_in_days = 14
}

data "aws_iam_policy_document" "collector" {
  statement {
    actions = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [
      "${aws_cloudwatch_log_group.application.arn}:log-stream:*"
    ]
  }

  statement {
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"]
  }
}

output "collector_policy" {
  value       = data.aws_iam_policy_document.collector.json
  description = "Attach to a separately configured collector workload identity."
}
