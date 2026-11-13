import { Injectable, inject } from '@angular/core';
import { environment } from '../../environments/environment';
import { HttpClient } from '@angular/common/http';

@Injectable()
export class OwnerService {
  private http = inject(HttpClient);
  entityUrl = environment.REST_API_URL + 'owners';

  getOwnerById(id: number) {
    return this.http.get<Owner>(this.entityUrl + '/' + id);
  }
}
