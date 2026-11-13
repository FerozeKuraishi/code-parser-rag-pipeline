package demo;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "owner.features")
class OwnerSettings {
    private boolean enabled;
}

class OwnerNotifications {
    @Value("${owner.notifications.enabled:false}")
    private boolean enabled;
}
