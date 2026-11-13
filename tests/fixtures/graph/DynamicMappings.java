package unsafe;

import jakarta.persistence.Table;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;

@RequestMapping(ExternalRoutes.BASE)
class UnknownBaseController {
    @GetMapping("/owners")
    public String owner() { return "owner"; }
}

@RequestMapping("/api")
class UnknownMethodController {
    @GetMapping(ExternalRoutes.OWNERS + "/{ownerId}")
    public String owner(int ownerId) { return "owner"; }

    @GetMapping(ExternalRoutes.BY_NAME)
    public String byName() { return "owner"; }
}

@RequestMapping("${owner.api.base}")
class ConfiguredController {
    @GetMapping("/{ownerId}")
    public String owner(int ownerId) { return "owner"; }
}

@Table(name = ExternalNames.PREFIX + "owners")
class UnknownTable {}

class UnknownTopics {
    @KafkaListener(topics = ExternalTopics.PREFIX + ".changed")
    public void receive(String event) {}
}
