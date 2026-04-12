output "alb_dns_name" {
  value       = aws_lb.main.dns_name
  description = "The DNS name of the ALB"
}

output "acm_certificate_validation_records" {
  value = [
    for dvo in aws_acm_certificate.main.domain_validation_options : {
      name   = dvo.resource_record_name
      type   = dvo.resource_record_type
      value  = dvo.resource_record_value
    }
  ]
  description = "DNS records to create in Cloudflare to validate the ACM certificate"
}

output "ec2_security_group_id" {
  value = aws_security_group.ec2.id
}

output "ecr_repository_url" {
  value       = aws_ecr_repository.main.repository_url
  description = "The URL of the ECR repository"
}
