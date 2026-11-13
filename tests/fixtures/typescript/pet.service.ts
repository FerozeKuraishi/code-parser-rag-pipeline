import { Injectable, inject } from '@angular/core';
import {environment} from '../../environments/environment';
import {Observable} from 'rxjs';
import {HttpClient} from '@angular/common/http';
import {catchError} from 'rxjs/operators';

@Injectable()
export class PetService {
  private http = inject(HttpClient);
  private entityUrl = environment.REST_API_URL + 'pets';

  getPets(): Observable<Pet[]> {
    return this.http.get<Pet[]>(this.entityUrl)
      .pipe(catchError(this.handlerError('getPets', [])));
  }

  getPetById(petId: string): Observable<Pet> {
    return this.http.get<Pet>(this.entityUrl + '/' + petId)
      .pipe(catchError(this.handlerError('getPetById', {} as Pet)));
  }

  addPet(pet: Pet): Observable<Pet> {
    const ownerId = pet.owner.id;
    const ownersUrl = environment.REST_API_URL + `owners/${ownerId}/pets`;
    return this.http.post<Pet>(ownersUrl, pet)
      .pipe(catchError(this.handlerError('addPet', pet)));
  }

  searchPets(name: string): Observable<Pet[]> {
    let url = this.entityUrl;
    if (name !== undefined) {
      url += '?name=' + name;
    }
    return this.http.get<Pet[]>(url);
  }
}
