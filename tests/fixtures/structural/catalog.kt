package demo

class Catalog {
    fun accept(value: String): String { return value.trim() }
    fun refresh(value: Int): Int { return value + 1 }
}

fun clean(value: String): String { return value.trim() }
