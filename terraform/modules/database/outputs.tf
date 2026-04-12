output "db_endpoint" {
  value       = aws_db_instance.main.endpoint
  description = "The connection endpoint for the database"
}

output "db_host" {
  value       = aws_db_instance.main.address
  description = "The hostname of the RDS instance"
}

output "db_port" {
  value       = aws_db_instance.main.port
  description = "The database port"
}
