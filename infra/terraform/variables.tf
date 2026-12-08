variable "project_name" {
  type        = string
  default     = "ai-visibility-platform"
  description = "Short project identifier used for resource naming."
}

variable "environment" {
  type        = string
  description = "Target environment: staging or production."

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "Environment must be staging or production."
  }
}

variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "Cloud region for managed storage and database services."
}
