package demo;

// @Table(name="ghost_table") @GetMapping("/fake") @KafkaListener(topics="fake")
public class Noise {
    private String annotationText = "@Table(name=\"ghost_table\") @GetMapping(\"/fake\")";
    private String topicText = "producer.send(\"fake-topic\", value)";

    public String quiet() {
        return "owners.findOwner(1) @KafkaListener(topics=\"fake\")";
    }
}
