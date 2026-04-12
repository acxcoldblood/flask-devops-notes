variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "instance_type" {
  type    = string
  default = "t3.micro"
}

variable "domain_name" {
  type        = string
  description = "The root domain name (e.g. dnotes.duckdns.org)"
}

variable "db_host" {
  type = string
}

variable "db_port" {
  type = string
}
