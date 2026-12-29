variable "aws_profile" {
  description = "Local temporary-credential profile; null uses the CI credential chain."
  type        = string
  default     = "nusatix-dev"
  nullable    = true
}

variable "ops_email" {
  description = "Operator email for SNS alarms. Confirm the subscription email."
  type        = string
  default     = ""
  sensitive   = true
}

variable "trusted_operator_arn" {
  description = "IAM role/user allowed to assume uploader and analyst roles."
  type        = string
}

variable "additional_operator_arns" {
  description = "Explicit additional deployment roles allowed to run role-based checks."
  type        = list(string)
  default     = []
}
