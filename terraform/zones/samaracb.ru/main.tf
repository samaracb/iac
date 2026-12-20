terraform {
  required_version = ">= 1.10.0, < 2.0.0"

  required_providers {
    regru = {
      source  = "sport24ru/regru"
      version = "= 1.0.2"
    }
  }

  backend "local" {}
}

variable "regru_username" {
  type      = string
  sensitive = true
  ephemeral = true
  nullable  = false
}

variable "regru_password" {
  type      = string
  sensitive = true
  ephemeral = true
  nullable  = false
}

provider "regru" {
  username = var.regru_username
  password = var.regru_password
}

module "dns" {
  source = "../../modules/dns-zone"

  zone = "samaracb.ru"
  sets = jsondecode(file("${path.module}/records.json")).sets
}
