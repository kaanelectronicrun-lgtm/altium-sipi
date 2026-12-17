object SIPILiveForm: TSIPILiveForm
  Left = 120
  Top = 120
  BorderIcons = [biSystemMenu]
  BorderStyle = bsToolWindow
  Caption = 'SI/PI canli'
  ClientHeight = 96
  ClientWidth = 380
  Color = clBtnFace
  Font.Charset = DEFAULT_CHARSET
  Font.Color = clWindowText
  Font.Height = -11
  Font.Name = 'Segoe UI'
  Font.Style = []
  FormStyle = fsStayOnTop
  OldCreateOrder = False
  Position = poDesigned
  OnClose = SIPILiveFormClose
  PixelsPerInch = 96
  TextHeight = 13
  object lblStatus: TLabel
    Left = 8
    Top = 6
    Width = 364
    Height = 28
    AutoSize = False
    Caption = 'Canli mod'
    WordWrap = True
  end
  object lblFocus: TLabel
    Left = 8
    Top = 36
    Width = 364
    Height = 26
    AutoSize = False
    Caption = ''
    WordWrap = True
  end
  object lblInterval: TLabel
    Left = 8
    Top = 72
    Width = 60
    Height = 13
    Caption = 'Aralik (s):'
  end
  object edtInterval: TEdit
    Left = 70
    Top = 68
    Width = 40
    Height = 21
    TabOrder = 0
    Text = '2'
    OnChange = edtIntervalChange
  end
  object btnExportNow: TButton
    Left = 196
    Top = 66
    Width = 100
    Height = 25
    Caption = 'Simdi aktar'
    TabOrder = 1
    OnClick = btnExportNowClick
  end
  object btnStop: TButton
    Left = 304
    Top = 66
    Width = 68
    Height = 25
    Caption = 'Durdur'
    TabOrder = 2
    OnClick = btnStopClick
  end
  object LiveTimer: TTimer
    Enabled = False
    Interval = 500
    OnTimer = LiveTimerTimer
    Left = 160
    Top = 64
  end
end
