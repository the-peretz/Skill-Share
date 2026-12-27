resource "aws_ecs_cluster" "cluster" { name = var.name }
resource "aws_service_discovery_private_dns_namespace" "internal" {
  name = "skillshare.internal"
  vpc  = aws_vpc.main.id
}
resource "aws_service_discovery_service" "scanner" {
  name = "scanner"
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.internal.id
    routing_policy = "MULTIVALUE"
    dns_records {
      ttl  = 10
      type = "A"
    }
  }
}
locals {
  tasks  = toset(concat(["api", "scanner", "web", "migrate"], var.guided ? ["setup"] : [], local.initialization ? ["bootstrap"] : []))
  ports  = { api = 8000, scanner = 8000, web = 8080 }
  images = { for k, r in aws_ecr_repository.images : k => "${r.repository_url}@sha256:${lookup(var.digests, k, format("%064d", 0))}" }
  trust = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ecs-tasks.amazonaws.com" } }]
  })
  secrets = {
    api = merge(var.integration_secret_arns, {
      DATABASE_URL = aws_secretsmanager_secret.app["runtime"].arn
      FERNET_KEY   = aws_secretsmanager_secret.app["gateway"].arn
    })
    bootstrap = {
      DBA_JSON      = aws_db_instance.db.master_user_secret[0].secret_arn
      RUNTIME_URL   = aws_secretsmanager_secret.app["runtime"].arn
      MIGRATION_URL = aws_secretsmanager_secret.app["migration"].arn
    }
    setup   = { DATABASE_URL = aws_secretsmanager_secret.app["runtime"].arn }
    migrate = { DATABASE_URL = aws_secretsmanager_secret.app["migration"].arn }
    scanner = {}
    web     = {}
  }
  env = {
    api = merge(var.api_settings, {
      AWS_REGION                   = var.region
      PUBLIC_ORIGIN                = "https://${var.hostname}"
      PACKAGE_STORAGE              = "s3"
      S3_BUCKET                    = var.bucket_name
      DATABASE_CA_FILE             = "/app/rds.pem"
      REQUIRE_INDEPENDENT_APPROVAL = "true"
    })
    bootstrap = { DATABASE_CA_FILE = "/app/rds.pem", RDS_HOST = aws_db_instance.db.address }
    setup = {
      DATABASE_CA_FILE = "/app/rds.pem"
      RDS_HOST         = aws_db_instance.db.address
      SETUP_SECRET_ARN = one(aws_secretsmanager_secret.setup[*].arn)
    }
    migrate = { DATABASE_CA_FILE = "/app/rds.pem" }
    scanner = {}
    web     = {}
  }
  commands = {
    api       = ["python", "start_api.py"]
    scanner   = ["uvicorn", "scanner:app", "--no-access-log", "--host", "0.0.0.0", "--port", "8000"]
    migrate   = ["python", "-m", "schema"]
    bootstrap = ["python", "bootstrap.py"]
    setup     = ["python", "bootstrap.py", "setup"]
    web       = []
  }
}
resource "aws_iam_role" "api" {
  name_prefix        = "${var.name}-packages-"
  assume_role_policy = local.trust
}
resource "aws_iam_role_policy_attachment" "packages" {
  role       = aws_iam_role.api.name
  policy_arn = module.storage.api_policy_arn
}
resource "aws_iam_role" "execution" {
  for_each           = local.tasks
  name_prefix        = "${var.name}-${each.key}-"
  assume_role_policy = local.trust
}
resource "aws_cloudwatch_log_group" "tasks" {
  for_each          = local.tasks
  name              = "/ecs/${var.name}/${each.key}"
  retention_in_days = 30
}
resource "aws_iam_role_policy" "execution" {
  for_each = local.tasks
  role     = aws_iam_role.execution[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"], Resource = aws_ecr_repository.images[each.key == "web" ? "web" : "api"].arn },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.tasks[each.key].arn}:*" }
      ], length(local.secrets[each.key]) > 0 ? [{
        Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = values(local.secrets[each.key])
    }] : [])
  })
}
resource "aws_ecs_task_definition" "task" {
  for_each                 = local.tasks
  family                   = "${var.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.execution[each.key].arn
  task_role_arn            = each.key == "setup" ? aws_iam_role.setup[0].arn : each.key == "api" ? aws_iam_role.api.arn : null
  container_definitions = jsonencode([{
    name                   = each.key
    essential              = true
    image                  = local.images[each.key == "web" ? "web" : "api"]
    command                = local.commands[each.key]
    readonlyRootFilesystem = each.key != "web"
    linuxParameters        = { capabilities = { drop = ["ALL"] } }
    portMappings           = [for k, port in local.ports : { containerPort = port, protocol = "tcp" } if k == each.key]
    environment            = [for k, v in local.env[each.key] : { name = k, value = v }]
    secrets                = [for k, v in local.secrets[each.key] : { name = k, valueFrom = v }]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = aws_cloudwatch_log_group.tasks[each.key].name, "awslogs-region" = var.region, "awslogs-stream-prefix" = "task" }
    }
  }])
  lifecycle {
    precondition {
      condition     = !var.enabled || length(var.digests) == 2
      error_message = "Supply both image digests before enabling the services."
    }
  }
}
resource "aws_ecs_service" "service" {
  for_each                           = local.ports
  name                               = each.key
  cluster                            = aws_ecs_cluster.cluster.id
  task_definition                    = aws_ecs_task_definition.task[each.key].arn
  desired_count                      = var.enabled ? 1 : 0
  launch_type                        = "FARGATE"
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    assign_public_ip = false
    subnets          = local.private
    security_groups  = [aws_security_group.sg[each.key].id]
  }
  dynamic "load_balancer" {
    for_each = each.key == "scanner" ? [] : [each.key]
    content {
      target_group_arn = aws_lb_target_group.target[each.key].arn
      container_name   = each.key
      container_port   = each.value
    }
  }
  dynamic "service_registries" {
    for_each = each.key == "scanner" ? [1] : []
    content { registry_arn = aws_service_discovery_service.scanner.arn }
  }
  depends_on = [aws_lb_listener_rule.api, aws_lb_listener_rule.web, aws_iam_role_policy.execution, aws_iam_role_policy_attachment.packages,
    aws_vpc_endpoint.private, aws_vpc_endpoint.s3, aws_vpc_security_group_egress_rule.path,
  aws_vpc_security_group_ingress_rule.path, aws_vpc_security_group_egress_rule.layers]
}
output "migration" {
  value = {
    cluster               = aws_ecs_cluster.cluster.arn
    task_definition       = aws_ecs_task_definition.task["migrate"].arn
    network_configuration = { awsvpcConfiguration = { subnets = local.private, securityGroups = [aws_security_group.sg["migrate"].id], assignPublicIp = "DISABLED" } }
  }
}
