terraform {
  required_providers {
    regru = {
      source  = "sport24ru/regru"
      version = "= 1.0.2"
    }
  }
}

variable "zone" {
  type = string
}

variable "sets" {
  description = "Наборы записей по типу и относительному имени. @ обозначает корень зоны."
  type = object({
    A    = map(list(string))
    AAAA = map(list(string))
    TXT  = map(list(string))
    MX   = map(list(object({ priority = number, servers = list(string) })))
  })
}

resource "regru_dns_a_record" "this" {
  for_each = var.sets.A
  zone     = var.zone
  name     = each.key
  records  = each.value
}

resource "regru_dns_aaaa_record" "this" {
  for_each = var.sets.AAAA
  zone     = var.zone
  name     = each.key
  records  = each.value
}

resource "regru_dns_txt_record" "this" {
  for_each = var.sets.TXT
  zone     = var.zone
  name     = each.key
  records  = each.value
}

resource "regru_dns_mx_record" "this" {
  for_each = var.sets.MX
  zone     = var.zone
  name     = each.key

  dynamic "record" {
    for_each = each.value
    content {
      priority = record.value.priority
      servers  = record.value.servers
    }
  }
}
