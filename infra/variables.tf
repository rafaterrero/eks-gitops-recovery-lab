variable "region" {
  type        = string
  description = "AWS region selected for the disposable lab."
}

variable "expected_account_id" {
  type        = string
  sensitive   = true
  description = "Dedicated AWS account ID. The provider rejects credentials for another account."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "Supply a 12-digit AWS account ID locally."
  }
}

variable "lab_name" {
  type        = string
  default     = "eks-gitops-recovery-lab"
  description = "Unique name for disposable resources. Use the same name as the kubeconfig alias."
  validation {
    condition     = can(regex("^eks-gitops-recovery-lab(-[a-z0-9]{1,10})?$", var.lab_name))
    error_message = "Use eks-gitops-recovery-lab with an optional short, lower-case suffix."
  }
}

variable "operator_cidr" {
  type        = string
  sensitive   = true
  description = "One public IPv4 address as a /32 for access to the EKS API."
  validation {
    condition     = can(cidrnetmask(var.operator_cidr)) && endswith(var.operator_cidr, "/32") && var.operator_cidr != "0.0.0.0/32"
    error_message = "Provide one reachable IPv4 address as /32."
  }
}

variable "github_oidc_subject" {
  type        = string
  sensitive   = true
  description = "Exact GitHub OIDC subject for the trusted repository and lab-publish environment."
  validation {
    condition     = can(regex("^repo:[A-Za-z0-9_.-]+(@[0-9]+)?/[A-Za-z0-9_.-]+(@[0-9]+)?:environment:lab-publish$", var.github_oidc_subject))
    error_message = "Supply the exact repo subject ending in :environment:lab-publish, without wildcards."
  }
}

variable "manage_github_oidc_provider" {
  type        = bool
  default     = false
  description = "Set true only when creating a lab-owned provider in a dedicated account with no existing GitHub provider."
}

variable "kubernetes_version" {
  type        = string
  default     = "1.36"
  description = "EKS Kubernetes minor. Verify standard support before provisioning."
}

variable "node_release_version" {
  type        = string
  default     = null
  description = "Optional EKS AL2023 x86_64 AMI release override for exact reproduction."
}
