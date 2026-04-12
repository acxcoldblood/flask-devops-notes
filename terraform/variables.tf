variable "aws_region" {
  default = "ap-south-1"
}

variable "project_name" {
  default = "devops-notes"
}

variable "environment" {
  default = "prod"
}

variable "vpc_cidr" {
  default = "10.0.0.0/16"
}

variable "domain_name" {
  description = "The domain name you have in Cloudflare (e.g., example.com)"
  type        = string
}

variable "instance_type" {
  default = "t3.micro"
}

variable "db_password" {
  description = "Password for the RDS MySQL instance"
  type        = string
  sensitive   = true
}
