variable "guided" {
  description = "Add private one-shot tasks for guided installation."
  type        = bool
  default     = false
}
variable "zone_id" {
  description = "Optional Route 53 public zone. Existing records are never overwritten."
  type        = string
  default     = ""
}

resource "aws_route53_record" "app" {
  count           = var.zone_id == "" ? 0 : 1
  zone_id         = var.zone_id
  name            = var.hostname
  type            = "A"
  allow_overwrite = false
  alias {
    name                   = aws_lb.public.dns_name
    zone_id                = aws_lb.public.zone_id
    evaluate_target_health = false
  }
}

resource "aws_secretsmanager_secret" "setup" {
  count       = var.guided ? 1 : 0
  name_prefix = "${var.name}/setup-"
}
resource "aws_iam_role" "setup" {
  count              = var.guided ? 1 : 0
  name_prefix        = "${var.name}-setup-writer-"
  assume_role_policy = local.trust
}
resource "aws_iam_role_policy" "setup" {
  count = var.guided ? 1 : 0
  role  = aws_iam_role.setup[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Action = ["secretsmanager:PutSecretValue"], Resource = aws_secretsmanager_secret.setup[0].arn
    }]
  })
}
locals {
  initialization = var.guided && !var.enabled && length(var.digests) == 2
}
output "guided_state" {
  value = var.guided ? {
    enabled      = var.enabled
    digests      = var.digests
    name         = var.name
    hostname     = var.hostname
    bucket_name  = var.bucket_name
    region       = var.region
    setup_secret = aws_secretsmanager_secret.setup[0].arn
    tasks        = { for k, t in aws_ecs_task_definition.task : k => t.arn }
  } : null
}
