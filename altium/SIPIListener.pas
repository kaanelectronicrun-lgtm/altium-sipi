{ ===========================================================================
  SIPIListener.pas  -  Altium Designer DelphiScript (form: SIPIListener.dfm)
  Saydam SI/PI panelinde (sipi overlay) bir ihlale / nete cift tiklayinca
  Python tarafi PcbDoc'un yanina  <KartAdi>.sipi.select.txt  yazar:
      1. satir : sira numarasi (her tiklamada degisir)
      2.. satir: net adlari
  Bu betik o dosyayi 500 ms'de bir okur; yeni bir sira numarasi gorunce
  netlerin iz, arc, via ve padlerini secer ve ekrani secime yakinlastirir.

  Kullanim:
    1. SIPIListener.pas ve SIPIListener.dfm dosyalarini ExportSIPI.pas ile
       ayni Script Project'e ekleyin.
    2. PCB aktifken: File > Run Script... > SIPIListener.pas > StartListener
       Kucuk "SI/PI dinleyici" penceresi acilir; acik kaldigi surece calisir.
    3. Dinleyici calismiyorsa (bazi Altium surumlerinde form zamanlayicisi
       beklenmedik davranabilir) SelectNetFromBridge prosedurunu bir kisayol
       tusuna baglayin: panelde cift tiklayin, Altium'da kisayola basin.

  Not: Bu betik Altium'da henuz denenmedi. Hata alirsaniz mesaji ve Altium
  surumunuzu not edin.
  =========================================================================== }

Var
  LastSeq : String;

Function BridgeFile(Board : IPCB_Board) : String;
Begin
  Result := ChangeFileExt(Board.FileName, '.sipi.select.txt');
End;

Function SelectNets(Board : IPCB_Board; Nets : TStringList) : Integer;
Var
  Iter : IPCB_BoardIterator;
  Prim : IPCB_Primitive;
Begin
  Result := 0;
  ResetParameters;
  AddStringParameter('Scope', 'All');
  RunProcess('PCB:DeSelect');

  Iter := Board.BoardIterator_Create;
  Iter.AddFilter_ObjectSet(MkSet(eTrackObject, eArcObject, eViaObject, ePadObject));
  Iter.AddFilter_LayerSet(AllLayers);
  Iter.AddFilter_Method(eProcessAll);
  Prim := Iter.FirstPCBObject;
  While Prim <> Nil Do
  Begin
    If Prim.Net <> Nil Then
      If Nets.IndexOf(Prim.Net.Name) >= 0 Then
      Begin
        Prim.Selected := True;
        Result := Result + 1;
      End;
    Prim := Iter.NextPCBObject;
  End;
  Board.BoardIterator_Destroy(Iter);

  If Result > 0 Then
  Begin
    ResetParameters;
    AddStringParameter('Action', 'Selected');
    RunProcess('PCB:Zoom');
  End;
  Board.GraphicallyInvalidate;
End;

{ Kopru dosyasini okur. Force=False iken yalnizca yeni sira numarasinda secer.
  Donus: secilen primitif sayisi, -1 = yeni istek yok / dosya yok. }
Function ProcessBridge(Force : Boolean; Var Info : String) : Integer;
Var
  Board : IPCB_Board;
  F     : String;
  L     : TStringList;
  Nets  : TStringList;
  I     : Integer;
Begin
  Result := -1;
  Info := '';
  Board := PCBServer.GetCurrentPCBBoard;
  If Board = Nil Then
  Begin
    Info := 'Aktif PCB yok';
    Exit;
  End;
  F := BridgeFile(Board);
  If Not FileExists(F) Then
  Begin
    Info := 'Bekleniyor: ' + ExtractFileName(F);
    Exit;
  End;

  L := TStringList.Create;
  Nets := TStringList.Create;
  Try
    Try
      L.LoadFromFile(F);
    Except
      Exit;   { Python o anda yaziyor olabilir; sonraki turda tekrar dene }
    End;
    If L.Count < 2 Then Exit;
    If (Not Force) And (L[0] = LastSeq) Then Exit;
    LastSeq := L[0];
    For I := 1 To L.Count - 1 Do
      If Trim(L[I]) <> '' Then Nets.Add(Trim(L[I]));
    Result := SelectNets(Board, Nets);
    Info := Nets.CommaText + '  (' + IntToStr(Result) + ' nesne)';
  Finally
    Nets.Free;
    L.Free;
  End;
End;

{ ---- Form olaylari ---------------------------------------------------- }

Procedure TSIPIListenerForm.Timer1Timer(Sender : TObject);
Var
  N    : Integer;
  Info : String;
Begin
  Timer1.Enabled := False;
  Try
    N := ProcessBridge(False, Info);
    If N >= 0 Then
      lblStatus.Caption := 'Secildi: ' + Info
    Else If Info <> '' Then
      lblStatus.Caption := Info;
  Finally
    Timer1.Enabled := True;
  End;
End;

Procedure TSIPIListenerForm.btnStopClick(Sender : TObject);
Begin
  Timer1.Enabled := False;
  Close;
End;

Procedure TSIPIListenerForm.SIPIListenerFormClose(Sender : TObject; Var Action : TCloseAction);
Begin
  Timer1.Enabled := False;
End;

{ ---- Calistirilacak prosedurler --------------------------------------- }

Procedure StartListener;
Var
  Board : IPCB_Board;
  L     : TStringList;
  F     : String;
Begin
  LastSeq := '';
  Board := PCBServer.GetCurrentPCBBoard;
  If Board <> Nil Then
  Begin
    { Eski bir istegi hemen uygulamamak icin mevcut sira numarasini al }
    F := BridgeFile(Board);
    If FileExists(F) Then
    Begin
      L := TStringList.Create;
      Try
        L.LoadFromFile(F);
        If L.Count > 0 Then LastSeq := L[0];
      Finally
        L.Free;
      End;
    End;
  End;
  SIPIListenerForm.lblStatus.Caption := 'Dinleniyor...';
  SIPIListenerForm.Timer1.Enabled := True;
  SIPIListenerForm.Show;
End;

{ Dinleyici olmadan elle kullanim: kisayol tusuna baglayin. }
Procedure SelectNetFromBridge;
Var
  N    : Integer;
  Info : String;
Begin
  N := ProcessBridge(True, Info);
  If N < 0 Then
    ShowMessage('SI/PI: ' + Info)
  Else If N = 0 Then
    ShowMessage('SI/PI: net bulunamadi: ' + Info);
End;
