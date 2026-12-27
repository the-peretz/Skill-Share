data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}
locals {
  zones   = { for i, az in slice(data.aws_availability_zones.available.names, 0, 2) : tostring(i) => az }
  private = [for s in aws_subnet.private : s.id]
}
resource "aws_vpc" "main" {
  cidr_block           = "10.78.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
}
resource "aws_subnet" "public" {
  for_each          = local.zones
  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 8, tonumber(each.key))
}
resource "aws_subnet" "private" {
  for_each          = local.zones
  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 8, 10 + tonumber(each.key))
}
resource "aws_internet_gateway" "public" { vpc_id = aws_vpc.main.id }
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.public.id
  }
}
resource "aws_route_table_association" "public" {
  for_each       = local.zones
  subnet_id      = aws_subnet.public[each.key].id
  route_table_id = aws_route_table.public.id
}
resource "aws_eip" "nat" {
  for_each = local.zones
  domain   = "vpc"
}
resource "aws_nat_gateway" "nat" {
  for_each      = local.zones
  allocation_id = aws_eip.nat[each.key].id
  subnet_id     = aws_subnet.public[each.key].id
  depends_on    = [aws_internet_gateway.public]
}
resource "aws_route_table" "private" {
  for_each = local.zones
  vpc_id   = aws_vpc.main.id
  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.nat[each.key].id
  }
}
resource "aws_route_table_association" "private" {
  for_each       = local.zones
  subnet_id      = aws_subnet.private[each.key].id
  route_table_id = aws_route_table.private[each.key].id
}
resource "aws_security_group" "sg" {
  for_each    = toset(["lb", "web", "api", "scanner", "migrate", "db", "endpoint"])
  vpc_id      = aws_vpc.main.id
  name_prefix = "${var.name}-${each.key}-"
}
resource "aws_vpc_security_group_ingress_rule" "https" {
  for_each          = var.client_cidrs
  security_group_id = aws_security_group.sg["lb"].id
  cidr_ipv4         = each.key
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
locals {
  paths = {
    frontend    = ["lb", "web", 8080]
    backend     = ["lb", "api", 8000]
    scan        = ["api", "scanner", 8000]
    db          = ["api", "db", 5432]
    migration   = ["migrate", "db", 5432]
    images      = ["scanner", "endpoint", 443]
    static      = ["web", "endpoint", 443]
    maintenance = ["migrate", "endpoint", 443]
    application = ["api", "endpoint", 443]
  }
}
resource "aws_vpc_security_group_ingress_rule" "path" {
  for_each                     = local.paths
  security_group_id            = aws_security_group.sg[each.value[1]].id
  referenced_security_group_id = aws_security_group.sg[each.value[0]].id
  ip_protocol                  = "tcp"
  from_port                    = each.value[2]
  to_port                      = each.value[2]
}
resource "aws_vpc_security_group_egress_rule" "path" {
  for_each                     = local.paths
  security_group_id            = aws_security_group.sg[each.value[0]].id
  referenced_security_group_id = aws_security_group.sg[each.value[1]].id
  ip_protocol                  = "tcp"
  from_port                    = each.value[2]
  to_port                      = each.value[2]
}
resource "aws_vpc_security_group_egress_rule" "api" {
  security_group_id = aws_security_group.sg["api"].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
resource "aws_vpc_endpoint" "private" {
  for_each            = toset(["ecr.api", "ecr.dkr", "logs", "secretsmanager"])
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  vpc_id              = aws_vpc.main.id
  subnet_ids          = local.private
  security_group_ids  = [aws_security_group.sg["endpoint"].id]
  private_dns_enabled = true
}
resource "aws_vpc_endpoint" "s3" {
  service_name    = "com.amazonaws.${var.region}.s3"
  vpc_id          = aws_vpc.main.id
  route_table_ids = [for rt in aws_route_table.private : rt.id]
}
resource "aws_vpc_security_group_egress_rule" "layers" {
  for_each          = toset(["scanner", "web", "migrate"])
  security_group_id = aws_security_group.sg[each.key].id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
