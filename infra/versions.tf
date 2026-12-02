terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.28.0"
    }
  }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.expected_account_id]

  default_tags {
    tags = { Project = "eks-gitops-recovery-lab", Environment = "disposable-lab" }
  }
}

data "aws_partition" "current" {}
data "aws_availability_zones" "available" {
  state = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

locals {
  name = var.lab_name
  zones = {
    for index, zone in slice(data.aws_availability_zones.available.names, 0, 2) :
    zone => index
  }
  policy_prefix = "arn:${data.aws_partition.current.partition}:iam::aws:policy"
}
