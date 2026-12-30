terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" { type = string }
variable "bucket_name" { type = string }
variable "hostname" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]+[.][a-z]+$", var.hostname))
    error_message = "Supply the fully qualified DNS hostname without a scheme or port."
  }
}
variable "certificate_arn" { type = string }
variable "name" {
  type    = string
  default = "skill-share"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,16}[a-z0-9]$", var.name)) && !strcontains(var.name, "--")
    error_message = "Use a unique lowercase deployment name between 3 and 18 characters."
  }
}
variable "client_cidrs" {
  type = set(string)
  validation {
    condition     = length(var.client_cidrs) > 0 && alltrue([for cidr in var.client_cidrs : can(cidrnetmask(cidr))])
    error_message = "Supply at least one trusted IPv4 CIDR."
  }
}
variable "enabled" {
  description = "Start services only after populating the secrets and running the migration."
  type        = bool
  default     = false
}
variable "digests" {
  description = "Image digests in this stack's ECR repositories, without the sha256 prefix."
  type        = map(string)
  default     = {}
  validation {
    condition     = alltrue([for k, v in var.digests : contains(["api", "web"], k) && can(regex("^[a-f0-9]{64}$", v))])
    error_message = "Specify the 64 hex characters for api and web."
  }
}
variable "alarm_actions" {
  type    = list(string)
  default = []
}
variable "api_settings" {
  type    = map(string)
  default = {}
  validation {
    condition = alltrue([for k in keys(var.api_settings) : contains([
      "MODEL_ALLOWED_BASE_URLS", "MODEL_MAX_OUTPUT_TOKENS", "OIDC_ENABLED", "OIDC_ISSUER", "OIDC_CLIENT_ID",
      "OIDC_AUTHORIZATION_URL", "OIDC_TOKEN_URL", "OIDC_JWKS_URL", "SCIM_ENABLED",
      "MCP_OAUTH_CLIENT_ID", "MCP_OAUTH_REDIRECT_URI", "GITHUB_IMPORT_ENABLED",
      "GITHUB_SYNC_ENABLED", "GITHUB_SYNC_REPO", "GITHUB_SYNC_ALLOWLIST",
      "DEPARTMENT_SLACK_ENABLED", "SLACK_ENABLED"
    ], k)])
    error_message = "Only the listed non-secret API settings are supported."
  }
}
variable "integration_secret_arns" {
  type    = map(string)
  default = {}
  validation {
    condition = alltrue([for k, v in var.integration_secret_arns :
      contains(["OIDC_CLIENT_SECRET", "SCIM_TOKEN", "SLACK_WEBHOOK_URL", "GITHUB_SYNC_TOKEN"], k) &&
    can(regex("^arn:aws:secretsmanager:[^:]+:[0-9]{12}:secret:[a-zA-Z0-9/_+=.@-]+$", v))])
    error_message = "Use a Secrets Manager ARN for each supported integration secret."
  }
}
provider "aws" {
  region = var.region
  default_tags { tags = { Project = var.name } }
}
module "storage" {
  source      = "./.."
  region      = var.region
  bucket_name = var.bucket_name
}
resource "aws_ecr_repository" "images" {
  for_each             = toset(["api", "web"])
  name                 = "${var.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
}
resource "aws_secretsmanager_secret" "app" {
  for_each                = toset(["runtime", "migration", "gateway"])
  name_prefix             = "${var.name}/${each.key}-"
  recovery_window_in_days = 30
}
resource "aws_db_subnet_group" "db" {
  name       = var.name
  subnet_ids = local.private
}
resource "aws_db_parameter_group" "db" {
  name_prefix = "${var.name}-"
  family      = "postgres16"
  parameter {
    name         = "rds.force_ssl"
    apply_method = "pending-reboot"
    value        = "1"
  }
}
resource "aws_db_instance" "db" {
  identifier                  = var.name
  engine                      = "postgres"
  engine_version              = "16"
  instance_class              = "db.t4g.small"
  allocated_storage           = 30
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = "skillshare"
  username                    = "skillshare_dba"
  manage_master_user_password = true
  publicly_accessible         = false
  multi_az                    = true
  db_subnet_group_name        = aws_db_subnet_group.db.name
  parameter_group_name        = aws_db_parameter_group.db.name
  vpc_security_group_ids      = [aws_security_group.sg["db"].id]
  backup_retention_period     = 14
  copy_tags_to_snapshot       = true
  deletion_protection         = true
  skip_final_snapshot         = false
  final_snapshot_identifier   = "${var.name}-final"
}
output "database" {
  value = { host = aws_db_instance.db.address, security_group = aws_security_group.sg["db"].id, dba_secret = aws_db_instance.db.master_user_secret[0].secret_arn }
}
output "image_repositories" { value = { for k, r in aws_ecr_repository.images : k => r.repository_url } }
output "secret_arns" { value = { for k, s in aws_secretsmanager_secret.app : k => s.arn } }
