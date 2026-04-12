output "alb_dns_name" {
  value = module.compute.alb_dns_name
}

output "acm_certificate_validation_records" {
  value = module.compute.acm_certificate_validation_records
}

output "db_endpoint" {
  value = module.database.db_endpoint
}

output "ecr_repository_url" {
  value = module.compute.ecr_repository_url
  description = "The ECR repository URL to push Docker images to"
}
