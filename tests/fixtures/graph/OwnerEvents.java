package demo;

import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.KafkaTemplate;

public class OwnerEvents {
    private KafkaTemplate<String, Owner> producer;

    @KafkaListener(topics = "owner.changed")
    public void receive(Owner owner) {
        producer.send("owner.saved", owner);
    }

    @KafkaListener(topics = "${owner.topic}")
    public void configuredTopic(Owner owner) {}

    public void dynamicTopic(String topic, Owner owner) {
        producer.send(topic, owner);
    }
}
