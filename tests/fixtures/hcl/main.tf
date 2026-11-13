resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"
}
resource "aws_security_group" "web" {
  name = "web"
  vpc_id = aws_vpc.main.id
  depends_on = [aws_vpc.main]
}
variable "environment" { default = "local" }
output "group_id" { value = aws_security_group.web.id }
