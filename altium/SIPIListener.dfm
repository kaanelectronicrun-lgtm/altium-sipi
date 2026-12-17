object SIPIListenerForm: TSIPIListenerForm
  Left = 100
  Top = 100
  BorderIcons = [biSystemMenu]
  BorderStyle = bsToolWindow
  Caption = 'SI/PI dinleyici'
  ClientHeight = 56
  ClientWidth = 320
  Color = clBtnFace
  Font.Charset = DEFAULT_CHARSET
  Font.Color = clWindowText
  Font.Height = -11
  Font.Name = 'Segoe UI'
  Font.Style = []
  FormStyle = fsStayOnTop
  OldCreateOrder = False
  Position = poDesigned
  OnClose = SIPIListenerFormClose
  PixelsPerInch = 96
  TextHeight = 13
  object lblStatus: TLabel
    Left = 8
    Top = 8
    Width = 240
    Height = 40
    AutoSize = False
    Caption = 'Dinleniyor...'
    WordWrap = True
  end
  object btnStop: TButton
    Left = 256
    Top = 14
    Width = 56
    Height = 25
    Caption = 'Durdur'
    TabOrder = 0
    OnClick = btnStopClick
  end
  object Timer1: TTimer
    Enabled = False
    Interval = 500
    OnTimer = Timer1Timer
    Left = 216
    Top = 8
  end
end
