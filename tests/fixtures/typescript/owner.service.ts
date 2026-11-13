import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';

@Injectable()
export class OwnerService {
  constructor(private http: HttpClient) {}
  getOwner(ownerId: number) {
    return this.http.get(`/api/owners/${ownerId}`);
  }
}
