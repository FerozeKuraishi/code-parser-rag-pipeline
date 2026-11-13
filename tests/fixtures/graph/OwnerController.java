package demo;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/owners/")
public class OwnerController {
    private OwnerService service;

    @GetMapping("/{ownerId}")
    public Owner getOwner(int ownerId) {
        return service.findOwner(ownerId);
    }
}
