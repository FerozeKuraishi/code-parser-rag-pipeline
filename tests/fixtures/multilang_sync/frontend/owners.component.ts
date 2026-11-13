import { Component } from '@angular/core';
import { HttpClient } from '@angular/common/http';

@Component({ selector: 'owners-view', templateUrl: './owners.component.html' })
export class OwnersComponent {
  constructor(private http: HttpClient) {}

  loadOwners() {
    return this.http.get('/api/owners');
  }
}
