{ ===========================================================================
  SIPILive.pas  -  Altium Designer DelphiScript (form: SIPILive.dfm)
  Canli SI/PI modu. Tek komut:  File > Run Script... > SIPILive.pas > StartLive

  StartLive su uc isi birlikte yapar:
    1. Karti hemen disa aktarir (<KartAdi>.sipi.json, ExportSIPI.pas ile ayni bicim).
    2. Kartta degisiklik olunca dosyayi yeniden yazar. Degisiklik, iz/arc/via
       geometrisinden ve stackup'tan hesaplanan bir imzayla yoklanir. Imza iki ardisik
       yoklamada ayni kalinca (kullanici durunca) yazilir; surukleme sirasinda yazmaz.
    3. Paneldeki cift tiklamalari Altium'da secer (SIPIListener.pas'taki kopru) ve
       Altium'da secilen netleri <KartAdi>.sipi.focus.txt dosyasina yazar; panel o
       netin empedansini, crosstalk'unu ve TDR'ini "Secili" sekmesinde gosterir.

  Gereken: ExportSIPI.pas, SIPIListener.pas (+ .dfm) ve SIPILive.pas (+ .dfm) ayni
  Script Project'te. Panel BASLAT.bat ile acilir ve ayni klasoru izler.

  Neden yoklama: DelphiScript'te PCB degisikligi icin olay dinleyici yok. Olay tabanli
  surum Altium SDK (C#) eklentisidir: altium/sdk klasoru.

  Performans: buyuk kartta disa aktarma Altium'u kisa sure durdurabilir. Formdaki
  "Aralik" yoklama araligidir; imza + aktarma suresi araligin 1/5'ini asarsa aralik
  kendiliginden uzatilir. Sureler formda gosterilir.

  Not: Bu betik Altium'da henuz denenmedi. Hata alirsaniz mesaji ve Altium
  surumunuzu not edin.
  =========================================================================== }

Var
  LiveRunning    : Boolean;
  LiveBoardFile  : String;
  LiveLastSig    : String;
  LivePendingSig : String;
  LiveLastFocus  : String;
  LiveFocusSeq   : Integer;
  LiveIntervalMs : Integer;
  LiveEffMs      : Integer;
  LiveNextCheck  : TDateTime;
  LiveExportMs   : Integer;
  LiveSigMs      : Integer;
  LiveExports    : Integer;

Function LiveMs(T0 : TDateTime) : Integer;
Begin
  Result := Round((Now - T0) * 86400000.0);
End;

{ Kartin geometri + stackup imzasi. Iz, arc ve via konumu, genisligi, katmani ve
  net adi uzunlugu toplanir; nesne sayisi da imzaya girer. }
Function LiveSignature(B : IPCB_Board) : String;
Var
  Iter  : IPCB_BoardIterator;
  P     : IPCB_Primitive;
  Stack : IPCB_LayerStack_V7;
  Lyr   : IPCB_LayerObject_V7;
  Cnt   : Integer;
  S, K  : Double;
Begin
  Cnt := 0;
  S := 0.0;
  Iter := B.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eTrackObject, eArcObject, eViaObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  P := Iter.FirstPCBObject;
  While P <> Nil Do
  Begin
    Cnt := Cnt + 1;
    If P.ObjectId = eTrackObject Then
      K := P.x1 + 3.0 * P.y1 + 7.0 * P.x2 + 11.0 * P.y2 + 13.0 * P.Width
    Else If P.ObjectId = eArcObject Then
      K := P.XCenter + 3.0 * P.YCenter + 7.0 * P.Radius + 11.0 * P.LineWidth +
           1000.0 * P.StartAngle + 7000.0 * P.EndAngle
    Else
      K := P.x + 3.0 * P.y + 7.0 * P.HoleSize + 11.0 * P.Size;
    K := K + 17.0 * P.Layer;
    If P.Net <> Nil Then K := K + 19.0 * Length(P.Net.Name);
    S := S + K * ((Cnt Mod 97) + 1);
    P := Iter.NextPCBObject;
  End;
  B.BoardIterator_Destroy(Iter);

  Stack := B.LayerStack_V7;
  Lyr := Stack.FirstLayer;
  While Lyr <> Nil Do
  Begin
    S := S + 23.0 * Lyr.CopperThickness;
    If Stack.NextLayer(Lyr) <> Nil Then
      S := S + 29.0 * Lyr.Dielectric.DielectricHeight + 31000.0 * Lyr.Dielectric.DielectricConstant;
    Lyr := Stack.NextLayer(Lyr);
  End;
  Result := IntToStr(Cnt) + ':' + FormatFloat('0', S);
End;

{ Altium'da secili nesnelerin netleri, satir satir (en fazla 500 nesneye bakilir). }
Function LiveSelectedNets(B : IPCB_Board) : String;
Var
  L    : TStringList;
  I, N : Integer;
  P    : IPCB_Primitive;
  Nm   : String;
Begin
  L := TStringList.Create;
  Try
    N := B.SelectecObjectCount;
    If N > 500 Then N := 500;
    For I := 0 To N - 1 Do
    Begin
      Nm := '';
      Try
        P := B.SelectecObject[I];
        If P <> Nil Then
        Begin
          If P.ObjectId = eNetObject Then Nm := P.Name
          Else If P.InNet Then Nm := P.Net.Name;
        End;
      Except
        Nm := '';
      End;
      If (Nm <> '') And (L.IndexOf(Nm) < 0) Then L.Add(Nm);
    End;
    L.Sort;
    Result := L.Text;
  Finally
    L.Free;
  End;
End;

Procedure LiveWriteFocus(B : IPCB_Board; Nets : String);
Var
  L : TStringList;
Begin
  LiveFocusSeq := LiveFocusSeq + 1;
  L := TStringList.Create;
  Try
    L.Text := Nets;
    L.Insert(0, IntToStr(LiveFocusSeq) + FormatDateTime('hhnnsszzz', Now));
    Try
      L.SaveToFile(ChangeFileExt(B.FileName, '.sipi.focus.txt'));
    Except
    End;
  Finally
    L.Free;
  End;
End;

Procedure LiveExport(B : IPCB_Board);
Var
  T0 : TDateTime;
Begin
  T0 := Now;
  SIPIWriteBoard(B);
  LiveExportMs := LiveMs(T0);
  LiveExports := LiveExports + 1;
End;

Procedure LiveSchedule;
Begin
  LiveEffMs := LiveIntervalMs;
  If (LiveSigMs + LiveExportMs) * 5 > LiveEffMs Then LiveEffMs := (LiveSigMs + LiveExportMs) * 5;
  LiveNextCheck := Now + LiveEffMs / 86400000.0;
End;

Procedure LiveShowStatus;
Begin
  SIPILiveForm.lblStatus.Caption := 'Canli: ' + IntToStr(LiveExports) + ' aktarim, son ' +
    IntToStr(LiveExportMs) + ' ms; imza ' + IntToStr(LiveSigMs) + ' ms; aralik ' +
    FormatFloat('0.0', LiveEffMs / 1000.0) + ' s';
End;

Procedure LiveResetBoard(B : IPCB_Board);
Var
  L : TStringList;
  F : String;
Begin
  LiveBoardFile := B.FileName;
  LiveLastSig := '';
  LivePendingSig := '';
  LiveLastFocus := LiveSelectedNets(B);
  { Panelden gelen eski bir secim istegini hemen uygulama (SIPIListener.pas'taki LastSeq) }
  LastSeq := '';
  F := ChangeFileExt(B.FileName, '.sipi.select.txt');
  If FileExists(F) Then
  Begin
    L := TStringList.Create;
    Try
      Try
        L.LoadFromFile(F);
        If L.Count > 0 Then LastSeq := L[0];
      Except
      End;
    Finally
      L.Free;
    End;
  End;
End;

{ Zamanlayicinin her turu (500 ms). }
Procedure LiveStep;
Var
  B    : IPCB_Board;
  T0   : TDateTime;
  Sig  : String;
  Foc  : String;
  Info : String;
  N    : Integer;
Begin
  B := PCBServer.GetCurrentPCBBoard;
  If B = Nil Then
  Begin
    SIPILiveForm.lblStatus.Caption := 'Aktif PCB yok (canli mod bekliyor)';
    Exit;
  End;
  If B.FileName <> LiveBoardFile Then
  Begin
    LiveResetBoard(B);
    LiveNextCheck := Now;
  End;

  { panel -> Altium: paneldeki cift tiklama }
  N := ProcessBridge(False, Info);
  If N >= 0 Then SIPILiveForm.lblFocus.Caption := 'Panelden secildi: ' + Info;

  { Altium -> panel: secili netler }
  Foc := LiveSelectedNets(B);
  If Foc <> LiveLastFocus Then
  Begin
    LiveLastFocus := Foc;
    LiveWriteFocus(B, Foc);
    If Foc = '' Then SIPILiveForm.lblFocus.Caption := 'Secili net yok'
    Else SIPILiveForm.lblFocus.Caption := 'Secili: ' + StringReplace(Trim(Foc), #13#10, ', ', MkSet(rfReplaceAll));
  End;

  { degisiklik yoklamasi }
  If Now < LiveNextCheck Then Exit;
  T0 := Now;
  Sig := LiveSignature(B);
  LiveSigMs := LiveMs(T0);
  If LiveLastSig = '' Then
  Begin
    LiveExport(B);
    LiveLastSig := Sig;
  End
  Else If Sig <> LiveLastSig Then
  Begin
    If Sig = LivePendingSig Then
    Begin
      LiveExport(B);
      LiveLastSig := Sig;
      LivePendingSig := '';
    End
    Else
      LivePendingSig := Sig;   { degisiklik suruyor olabilir; bir sonraki yoklamada ayniysa yaz }
  End;
  LiveSchedule;
  LiveShowStatus;
End;

{ ---- Form olaylari ---------------------------------------------------- }

Procedure TSIPILiveForm.LiveTimerTimer(Sender : TObject);
Begin
  LiveTimer.Enabled := False;
  Try
    Try
      LiveStep;
    Except
      lblStatus.Caption := 'Hata olustu; bir sonraki turda tekrar denenecek';
    End;
  Finally
    LiveTimer.Enabled := LiveRunning;
  End;
End;

Procedure TSIPILiveForm.edtIntervalChange(Sender : TObject);
Var
  V : Double;
Begin
  Try
    V := StrToFloat(StringReplace(edtInterval.Text, ',', '.', MkSet(rfReplaceAll)));
  Except
    Exit;
  End;
  If V < 0.5 Then V := 0.5;
  LiveIntervalMs := Round(V * 1000);
  LiveSchedule;
End;

Procedure TSIPILiveForm.btnExportNowClick(Sender : TObject);
Var
  B : IPCB_Board;
Begin
  B := PCBServer.GetCurrentPCBBoard;
  If B = Nil Then Exit;
  LiveExport(B);
  LiveLastSig := LiveSignature(B);
  LivePendingSig := '';
  LiveShowStatus;
End;

Procedure TSIPILiveForm.btnStopClick(Sender : TObject);
Begin
  LiveRunning := False;
  LiveTimer.Enabled := False;
  Close;
End;

Procedure TSIPILiveForm.SIPILiveFormClose(Sender : TObject; Var Action : TCloseAction);
Begin
  LiveRunning := False;
  LiveTimer.Enabled := False;
End;

{ ---- Calistirilacak prosedurler --------------------------------------- }

Procedure StartLive;
Var
  B : IPCB_Board;
Begin
  B := PCBServer.GetCurrentPCBBoard;
  If B = Nil Then
  Begin
    ShowMessage('Once bir PCB dokumani acin.');
    Exit;
  End;
  If LiveIntervalMs < 500 Then LiveIntervalMs := 2000;
  LiveExports := 0;
  LiveSigMs := 0;
  LiveExportMs := 0;
  LiveResetBoard(B);
  LiveNextCheck := Now;          { ilk turda hemen disa aktarir }
  LiveRunning := True;
  SIPILiveForm.edtInterval.Text := FormatFloat('0.#', LiveIntervalMs / 1000.0);
  SIPILiveForm.lblStatus.Caption := 'Canli mod basliyor...';
  SIPILiveForm.lblFocus.Caption := 'Altium''da bir net secin; panel "Secili" sekmesinde gosterir.';
  SIPILiveForm.LiveTimer.Enabled := True;
  SIPILiveForm.Show;
End;

Procedure StopLive;
Begin
  LiveRunning := False;
  SIPILiveForm.LiveTimer.Enabled := False;
  SIPILiveForm.Close;
End;
