package demo;

import java.util.List;

/** A tiny fixture with overloaded methods and nested declarations. */
public class Example {
    private String label = "keep  two spaces";

    public String find(String input) {
        return label + input;
    }

    public int find(int input) {
        return input + 1;
    }

    public List<String> values(List<String> input) {
        return input;
    }

    public static class Inner {
        public boolean ready() {
            return true;
        }
    }
}
