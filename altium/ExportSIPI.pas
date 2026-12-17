{ ===========================================================================
  ExportSIPI.pas  -  Altium Designer DelphiScript
  Aktif PCB'nin stackup, net, iz (track), arc ve via verisini
  altium-sipi/1 JSON bicimine yazar. Python tarafi (sipi) bu dosyayi okur.

  Kullanim:
    1. File > New > Project > Script Project olustur, bu dosyayi projeye ekle.
    2. PCB dokumani aktifken: File > Run Script... > ExportSIPI.pas > ExportSIPI
    3. Cikti: PcbDoc ile ayni klasorde  <KartAdi>.sipi.json

  Canli mod: SIPILive.pas > StartLive bu dosyadaki SIPIWriteBoard'u kullanir
  (uc .pas dosyasi ayni Script Project'te olmali).

  Notlar:
    - Tum uzunluklar mm, koordinatlar kart orijinine goredir.
    - Turkce Windows'ta ondalik ayirac virgul oldugu icin Num() noktaya cevirir.
    - Eski tip (hatch) polygon izleri ve keepout primitifleri atlanir.
    - V7 Layer Stack API'si Df (tan d) vermez; Python tarafi kurallardaki
      malzeme tablosundan doldurur.
    - Altium surumleri arasinda API farklari olabilir. Calismazsa hata
      mesajini ve Altium surumunuzu not edin.
  =========================================================================== }

Var
  SxOut   : TStringList;
  SxBoard : IPCB_Board;

Function Num(V : Double) : String;
Begin
  Result := StringReplace(FormatFloat('0.######', V), ',', '.', MkSet(rfReplaceAll));
End;

Function MM(C : TCoord) : String;
Begin
  Result := Num(CoordToMMs(C));
End;

Function Esc(S : String) : String;
Var
  R : String;
Begin
  R := StringReplace(S, '\', '\\', MkSet(rfReplaceAll));
  R := StringReplace(R, '"', '\"', MkSet(rfReplaceAll));
  R := StringReplace(R, #9, ' ', MkSet(rfReplaceAll));
  Result := R;
End;

Function NetName(Prim : IPCB_Primitive) : String;
Begin
  If Prim.Net = Nil Then Result := '' Else Result := Esc(Prim.Net.Name);
End;

Function DielType(D : IPCB_DielectricObject) : String;
Begin
  Result := 'other';
  If D.DielectricType = eCore Then Result := 'core';
  If D.DielectricType = ePrePreg Then Result := 'prepreg';
End;

Procedure WriteLayers;
Var
  Stack   : IPCB_LayerStack_V7;
  Lyr     : IPCB_LayerObject_V7;
  NextLyr : IPCB_LayerObject_V7;
  D       : IPCB_DielectricObject;
  Kind    : String;
  Line    : String;
  L       : TLayer;
Begin
  SxOut.Add('"layers": [');
  Stack := SxBoard.LayerStack_V7;
  Lyr := Stack.FirstLayer;
  While Lyr <> Nil Do
  Begin
    NextLyr := Stack.NextLayer(Lyr);
    L := Lyr.LayerID;
    If (L >= eInternalPlane1) And (L <= eInternalPlane16) Then Kind := 'plane' Else Kind := 'signal';

    Line := '  {"id": "' + Esc(Layer2String(L)) + '", "name": "' + Esc(Lyr.Name) +
            '", "kind": "' + Kind + '", "copper_mm": ' + MM(Lyr.CopperThickness) + ', "diel": ';
    If NextLyr <> Nil Then
    Begin
      D := Lyr.Dielectric;   // bu bakir katmanin ALTINDAKI dielektrik
      Line := Line + '{"name": "' + Esc(D.Name) + '", "material": "' + Esc(D.DielectricMaterial) +
              '", "type": "' + DielType(D) + '", "height_mm": ' + MM(D.DielectricHeight) +
              ', "er": ' + Num(D.DielectricConstant) + '}}';
      Line := Line + ',';
    End
    Else
      Line := Line + 'null}';
    SxOut.Add(Line);
    Lyr := NextLyr;
  End;
  SxOut.Add('],');
End;

Procedure WriteNets;
Var
  Iter  : IPCB_BoardIterator;
  N     : IPCB_Net;
  First : Boolean;
Begin
  SxOut.Add('"nets": [');
  First := True;
  Iter := SxBoard.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eNetObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  N := Iter.FirstPCBObject;
  While N <> Nil Do
  Begin
    If Not First Then SxOut[SxOut.Count - 1] := SxOut[SxOut.Count - 1] + ',';
    SxOut.Add('  {"name": "' + Esc(N.Name) + '"}');
    First := False;
    N := Iter.NextPCBObject;
  End;
  SxBoard.BoardIterator_Destroy(Iter);
  SxOut.Add('],');
End;

Procedure WriteTracks;
Var
  Iter  : IPCB_BoardIterator;
  T     : IPCB_Track;
  First : Boolean;
  X0, Y0: TCoord;
Begin
  X0 := SxBoard.XOrigin; Y0 := SxBoard.YOrigin;
  SxOut.Add('"tracks": [');
  First := True;
  Iter := SxBoard.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eTrackObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  T := Iter.FirstPCBObject;
  While T <> Nil Do
  Begin
    If (Not T.InPolygon) And (Not T.IsKeepout) Then
    Begin
      If Not First Then SxOut[SxOut.Count - 1] := SxOut[SxOut.Count - 1] + ',';
      SxOut.Add('  {"net": "' + NetName(T) + '", "layer": "' + Esc(Layer2String(T.Layer)) +
              '", "x1": ' + MM(T.x1 - X0) + ', "y1": ' + MM(T.y1 - Y0) +
              ', "x2": ' + MM(T.x2 - X0) + ', "y2": ' + MM(T.y2 - Y0) +
              ', "w": ' + MM(T.Width) + '}');
      First := False;
    End;
    T := Iter.NextPCBObject;
  End;
  SxBoard.BoardIterator_Destroy(Iter);
  SxOut.Add('],');
End;

Procedure WriteArcs;
Var
  Iter  : IPCB_BoardIterator;
  A     : IPCB_Arc;
  First : Boolean;
Begin
  SxOut.Add('"arcs": [');
  First := True;
  Iter := SxBoard.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eArcObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  A := Iter.FirstPCBObject;
  While A <> Nil Do
  Begin
    If (Not A.InPolygon) And (Not A.IsKeepout) Then
    Begin
      If Not First Then SxOut[SxOut.Count - 1] := SxOut[SxOut.Count - 1] + ',';
      SxOut.Add('  {"net": "' + NetName(A) + '", "layer": "' + Esc(Layer2String(A.Layer)) +
              '", "xc": ' + MM(A.XCenter - SxBoard.XOrigin) + ', "yc": ' + MM(A.YCenter - SxBoard.YOrigin) +
              ', "r": ' + MM(A.Radius) + ', "a0": ' + Num(A.StartAngle) + ', "a1": ' + Num(A.EndAngle) +
              ', "w": ' + MM(A.LineWidth) + '}');
      First := False;
    End;
    A := Iter.NextPCBObject;
  End;
  SxBoard.BoardIterator_Destroy(Iter);
  SxOut.Add('],');
End;

Procedure WriteVias;
Var
  Iter  : IPCB_BoardIterator;
  V     : IPCB_Via;
  First : Boolean;
Begin
  SxOut.Add('"vias": [');
  First := True;
  Iter := SxBoard.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eViaObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  V := Iter.FirstPCBObject;
  While V <> Nil Do
  Begin
    If Not First Then SxOut[SxOut.Count - 1] := SxOut[SxOut.Count - 1] + ',';
    SxOut.Add('  {"net": "' + NetName(V) + '", "x": ' + MM(V.x - SxBoard.XOrigin) +
            ', "y": ' + MM(V.y - SxBoard.YOrigin) + ', "hole": ' + MM(V.HoleSize) +
            ', "d": ' + MM(V.Size) + ', "from": "' + Esc(Layer2String(V.LowLayer)) +
            '", "to": "' + Esc(Layer2String(V.HighLayer)) + '"}');
    First := False;
    V := Iter.NextPCBObject;
  End;
  SxBoard.BoardIterator_Destroy(Iter);
  SxOut.Add(']');
End;

{ Aktif karti JSON'a yazar ve dosya adini dondurur (mesaj gostermez).
  Dosya once .tmp olarak yazilir, sonra adi degistirilir; Python tarafi yarim dosya okumaz.
  SIPILive.pas bunu her degisiklikte cagirir. }
Function SIPIWriteBoard(B : IPCB_Board) : String;
Var
  FileName, Tmp : String;
Begin
  Result := '';
  If B = Nil Then Exit;
  SxBoard := B;
  SxOut := TStringList.Create;
  Try
    SxOut.Add('{');
    SxOut.Add('"format": "altium-sipi/1",');
    SxOut.Add('"source": "' + Esc(SxBoard.FileName) + '",');
    SxOut.Add('"units": "mm",');
    WriteLayers;
    WriteNets;
    WriteTracks;
    WriteArcs;
    WriteVias;
    SxOut.Add('}');
    FileName := ChangeFileExt(SxBoard.FileName, '.sipi.json');
    Tmp := FileName + '.tmp';
    SxOut.SaveToFile(Tmp);
    If FileExists(FileName) Then DeleteFile(FileName);
    If Not RenameFile(Tmp, FileName) Then SxOut.SaveToFile(FileName);
    Result := FileName;
  Finally
    SxOut.Free;
  End;
End;

Procedure ExportSIPI;
Var
  FileName : String;
Begin
  If PCBServer.GetCurrentPCBBoard = Nil Then
  Begin
    ShowMessage('Once bir PCB dokumani acin.');
    Exit;
  End;
  FileName := SIPIWriteBoard(PCBServer.GetCurrentPCBBoard);
  ShowMessage('SI/PI verisi yazildi:' + #13#10 + FileName);
End;
