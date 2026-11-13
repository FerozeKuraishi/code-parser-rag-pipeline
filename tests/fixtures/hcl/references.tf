data "cloud_image" "base" {
  latest = true
}
module "network" {
  source = "./network"
}
resource "cloud_server" "web" {
  name = "café 東京"
  image = data.cloud_image.base.id
  network = module.network.id
  replicas = var.replicas
  ignored = [local.name, each.key, count.index, self.id, path.module, terraform.workspace]
  text = "cloud_server.fake.id"
  template = "server ${cloud_server.db.id}"
  depends_on = [cloud_server.db, module.network]
  ingress {
    source = cloud_server.db.id
  }
}
resource "cloud_server" "db" {
  name = "database"
}
variable "replicas" {
  default = 1
}
variable "label" {
  default = "hello  world"
}
output "web_id" {
  value = cloud_server.web.id
}
output "database_id" {
  value = cloud_server.db.id
}
