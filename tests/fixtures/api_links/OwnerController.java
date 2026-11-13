package example.rest;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.RequestMapping;
import example.rest.api.OwnersApi;

@RestController
@RequestMapping("/api")
public class OwnerController implements OwnersApi {
    @Override
    public String getOwner(Integer ownerId) {
        return "owner";
    }
}
