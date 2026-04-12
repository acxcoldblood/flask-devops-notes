terraform {
  backend "s3" {
    bucket         = "dnotes-tf-state-1928"
    key            = "prod/terraform.tfstate"
    region         = "ap-south-1"
    dynamodb_table = "devops-notes-tf-locks"
    encrypt        = true
  }
}
