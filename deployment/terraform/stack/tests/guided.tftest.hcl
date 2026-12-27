mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a", "us-east-1b"] }
  }
}

variables {
  region          = "us-east-1"
  bucket_name     = "example-skill-share-packages"
  hostname        = "skills.example.org"
  certificate_arn = "arn:aws:acm:us-east-1:123456789012:certificate/12345678-1234-1234-1234-123456789012"
  client_cidrs    = ["192.0.2.0/24"]
  guided          = true
}

run "infrastructure" {
  command = plan
  assert {
    condition     = !contains(keys(aws_ecs_task_definition.task), "bootstrap") && alltrue([for s in aws_ecs_service.service : s.desired_count == 0])
    error_message = "Initial provisioning must leave services and the database initializer off."
  }
}

run "migration" {
  command = plan
  variables {
    digests = { api = sha256("api"), web = sha256("web") }
  }
  assert {
    condition     = contains(keys(aws_ecs_task_definition.task), "bootstrap") && alltrue([for s in aws_ecs_service.service : s.desired_count == 0])
    error_message = "Run the bootstrap task with disabled services."
  }
}

run "activation" {
  command = plan
  variables {
    digests = { api = sha256("api"), web = sha256("web") }
    enabled = true
  }
  assert {
    condition     = !contains(keys(aws_iam_role.execution), "bootstrap") && alltrue([for s in aws_ecs_service.service : s.desired_count == 1])
    error_message = "Do not retain the temporary bootstrap role after activation."
  }
}

override_module {
  target  = module.storage
  outputs = { api_policy_arn = "arn:aws:iam::123456789012:policy/example" }
}
