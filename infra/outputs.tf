output "cluster_name" {
  value = aws_eks_cluster.lab.name
}
output "registry_repository" {
  value     = aws_ecr_repository.lab.repository_url
  sensitive = true
}
output "ci_role_arn" {
  value     = aws_iam_role.ci.arn
  sensitive = true
}
