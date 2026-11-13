package custom;

@interface Table { String name(); }
@interface GetMapping { String value(); }
@interface KafkaListener { String topics(); }

@Table(name = "ghost_table")
class FakeEntity {}

class FakeController {
    @GetMapping("/ghost")
    public String view() { return "ghost"; }
}

class FakeConsumer {
    @KafkaListener(topics = "ghost.changed")
    public void receive(String event) {}
}

class KafkaTemplate<T, U> {
    public void send(String name, U value) {}
}

class FakeProducer {
    private KafkaTemplate<String, String> producer;
    public void publish() { producer.send("ghost.saved", "value"); }
}
