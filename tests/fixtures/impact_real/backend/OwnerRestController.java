package demo;

import demo.api.OwnersApi;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class OwnerRestController implements OwnersApi {
    private OwnerService service;

    @Override
    public Owner getOwner(Integer ownerId) {
        return service.findOwner(ownerId);
    }
}
