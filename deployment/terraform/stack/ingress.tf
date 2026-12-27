resource "aws_lb" "public" {
  name                       = var.name
  subnets                    = [for s in aws_subnet.public : s.id]
  security_groups            = [aws_security_group.sg["lb"].id]
  drop_invalid_header_fields = true
  idle_timeout               = 300
  depends_on                 = [aws_internet_gateway.public]
}
resource "aws_lb_target_group" "target" {
  for_each             = toset(["api", "web"])
  port                 = local.ports[each.key]
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = aws_vpc.main.id
  deregistration_delay = 30
  health_check {
    path              = each.key == "api" ? "/health/ready" : "/"
    healthy_threshold = 2
    interval          = 15
  }
}
resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.public.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn
  default_action {
    type = "fixed-response"
    fixed_response {
      content_type = "text/plain"
      status_code  = "404"
    }
  }
}
resource "aws_lb_listener_rule" "api" {
  for_each     = { api = ["/api*", "/mcp*", "/scim*"], metadata = ["/.well-known*", "/health*"] }
  listener_arn = aws_lb_listener.https.arn
  priority     = each.key == "api" ? 10 : 11
  condition {
    host_header { values = [var.hostname] }
  }
  condition {
    path_pattern { values = each.value }
  }
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.target["api"].arn
  }
}
resource "aws_lb_listener_rule" "web" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 100
  condition {
    host_header { values = [var.hostname] }
  }
  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.target["web"].arn
  }
}
resource "aws_cloudwatch_metric_alarm" "targets" {
  for_each            = aws_lb_target_group.target
  alarm_name          = "${var.name}-${each.key}-unavailable"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  dimensions          = { LoadBalancer = aws_lb.public.arn_suffix, TargetGroup = each.value.arn_suffix }
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  evaluation_periods  = 3
  period              = 60
  statistic           = "Maximum"
  treat_missing_data  = "breaching"
  actions_enabled     = var.enabled
  alarm_actions       = var.alarm_actions
}
resource "aws_cloudwatch_metric_alarm" "space" {
  alarm_name          = "${var.name}-db-low-storage"
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = aws_db_instance.db.identifier }
  comparison_operator = "LessThanThreshold"
  threshold           = 5368709120
  evaluation_periods  = 3
  period              = 300
  statistic           = "Minimum"
  alarm_actions       = var.alarm_actions
}
output "alias" {
  value = { dns_name = aws_lb.public.dns_name, zone_id = aws_lb.public.zone_id }
}
