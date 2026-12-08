output "evidence_bucket_name" {
  value       = aws_s3_bucket.evidence.bucket
  description = "Private S3 bucket name for tenant-scoped evidence objects."
}

output "evidence_bucket_arn" {
  value       = aws_s3_bucket.evidence.arn
  description = "ARN of the private evidence bucket."
}
