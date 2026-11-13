package demo;

import org.springframework.data.jpa.repository.JpaRepository;

public interface OwnerRepository extends JpaRepository<Owner, Integer>, AuditedOwnerRepository {
    Owner findOwner(int id);
}
